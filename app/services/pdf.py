import logging
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException, status
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload
from weasyprint import HTML

from app.models import DokumentMagazynowy, Faktura, Firma, Klient, Oferta, ZamowienieDoDostawcy
from app.models.enums import StatusKsef, StawkaVat, TypDokumentu, TypDokumentuMagazynowego
from app.models.pozycja_dokumentu_magazynowego import PozycjaDokumentuMagazynowego
from app.sciezki import katalog_bazowy
from app.services.faktury import podsumowanie_wg_stawek
from app.services.ksef_qr import link_weryfikacyjny, qr_data_uri

logger = logging.getLogger(__name__)

TEMPLATES_DIR = katalog_bazowy() / "app" / "templates"

TYTULY_DOKUMENTU: dict[TypDokumentu, str] = {
    TypDokumentu.FAKTURA_VAT: "Faktura VAT",
    TypDokumentu.PROFORMA: "Faktura pro forma",
    TypDokumentu.FAKTURA_ZALICZKOWA: "Faktura zaliczkowa",
    TypDokumentu.FAKTURA_KONCOWA: "Faktura rozliczeniowa (końcowa)",
    TypDokumentu.FAKTURA_KORYGUJACA: "Faktura korygująca",
    TypDokumentu.NOTA_KORYGUJACA: "Nota korygująca",
    TypDokumentu.RACHUNEK: "Rachunek",
}

ETYKIETY_STAWEK_VAT: dict[StawkaVat, str] = {
    StawkaVat.STAWKA_23: "23%",
    StawkaVat.STAWKA_8: "8%",
    StawkaVat.STAWKA_5: "5%",
    StawkaVat.STAWKA_0: "0%",
    StawkaVat.ZW: "zw.",
}

# Typy, dla ktorych sekcja "podsumowanie wg stawek VAT" nie ma sensu: RACHUNEK bo wystawca
# jest zwolniony z VAT (wszystkie pozycje to i tak "zw."), NOTA_KORYGUJACA bo w ogole nie ma
# pozycji z cenami (koryguje bledy formalne, nie kwoty).
TYPY_BEZ_PODSUMOWANIA_VAT = {TypDokumentu.RACHUNEK, TypDokumentu.NOTA_KORYGUJACA}

TYTULY_DOKUMENTU_MAGAZYNOWEGO: dict[TypDokumentuMagazynowego, str] = {
    TypDokumentuMagazynowego.PZ: "Przyjęcie zewnętrzne",
    TypDokumentuMagazynowego.WZ: "Wydanie z magazynu",
    TypDokumentuMagazynowego.PW: "Przyjęcie wewnętrzne",
    TypDokumentuMagazynowego.RW: "Rozchód wewnętrzny",
    TypDokumentuMagazynowego.MM: "Przesunięcie międzymagazynowe",
}

# Typy z zewnetrznym kontrahentem (blok Dostawca/Odbiorca na wydruku) - PW/RW/MM
# sa czysto wewnetrzne, bez zadnej strony zewnetrznej (patrz app/models/dokument_magazynowy.py).
TYPY_MAGAZYNOWE_Z_KONTRAHENTEM = {TypDokumentuMagazynowego.WZ, TypDokumentuMagazynowego.PZ}

# Sekcja "potwierdzenie odbioru" (podpis) ma sens tylko tam, gdzie w fizycznym
# wydaniu/przyjeciu bierze udzial czlowiek spoza firmy - WZ (wydajemy komus),
# PZ (dostawca fizycznie dostarcza), RW (wydajemy np. na budowe/pracownikowi).
# PW/MM sa czysto wewnetrznymi przesunieciami bez zewnetrznej strony do podpisu.
TYPY_MAGAZYNOWE_Z_POTWIERDZENIEM_ODBIORU = {
    TypDokumentuMagazynowego.WZ,
    TypDokumentuMagazynowego.PZ,
    TypDokumentuMagazynowego.RW,
}


def _grosze_na_zlote(grosze: int) -> str:
    zlote = Decimal(grosze) / Decimal(100)
    tekst = f"{zlote:,.2f}"
    return tekst.replace(",", " ").replace(".", ",")


def _etykieta_stawki_vat(stawka: StawkaVat) -> str:
    return ETYKIETY_STAWEK_VAT[stawka]


def _format_ilosci(ilosc: Decimal) -> str:
    """3.000 -> "3", 2.500 -> "2,5" - baza trzyma ilosc z 3 miejscami."""
    tekst = f"{Decimal(ilosc):f}"
    if "." in tekst:
        tekst = tekst.rstrip("0").rstrip(".")
    return tekst.replace(".", ",")


_jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html"]),
)
_jinja_env.filters["grosze_na_zlote"] = _grosze_na_zlote
_jinja_env.filters["etykieta_stawki_vat"] = _etykieta_stawki_vat
_jinja_env.filters["ilosc"] = _format_ilosci


def _logo_uri(logo_path: str | None) -> str | None:
    if not logo_path:
        return None
    try:
        return Path(logo_path).resolve(strict=True).as_uri()
    except (OSError, ValueError):
        # Brakujacy/nieprawidlowy plik logo - PDF generuje sie bez logo, nie wywala sie.
        return None


def _pobierz_fakture_do_pdf(db: Session, faktura_id: int) -> Faktura:
    """Dedykowany loader (nie pobierz_fakture z faktury.py) - PDF potrzebuje dodatkowo
    danych sprzedawcy (Faktura.klient.firma) i, gdy ustawione, pozycji dokumentu
    powiazanego (do wyliczenia sum na fakturze koncowej/korygujacej).
    """
    zapytanie = (
        select(Faktura)
        .options(
            selectinload(Faktura.pozycje),
            joinedload(Faktura.klient).joinedload(Klient.firma),
            joinedload(Faktura.dokument_powiazany).selectinload(Faktura.pozycje),
        )
        .where(Faktura.id == faktura_id)
    )
    faktura = db.execute(zapytanie).unique().scalar_one_or_none()
    if faktura is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nie znaleziono faktury o podanym id.",
        )
    return faktura


def _kontekst_ksef(faktura: Faktura) -> dict:
    """Numer KSeF i KOD I tylko dla faktur przyjetych - przy odrzuceniu jako
    duplikat numer_ksef i zapisany XML dotycza roznych dokumentow."""
    przyjeta = faktura.status_ksef == StatusKsef.PRZYJETA and bool(faktura.numer_ksef)
    link = None
    if przyjeta and faktura.ksef_xml and faktura.ksef_srodowisko:
        # Uszkodzony zapis XML nie moze zablokowac wydruku faktury.
        try:
            link = link_weryfikacyjny(faktura.ksef_xml, faktura.ksef_srodowisko)
        except Exception:
            logger.warning("Faktura %s: nie można zbudować kodu QR KSeF", faktura.id, exc_info=True)
    return {
        "ksef_numer": faktura.numer_ksef if przyjeta else None,
        "ksef_link": link,
        "ksef_qr_uri": qr_data_uri(link) if link else None,
        "ksef_testowe": przyjeta and faktura.ksef_srodowisko == "testowe",
    }


def _zbuduj_kontekst(faktura: Faktura) -> dict:
    typ = faktura.typ_dokumentu
    pokaz_tabele_pozycji = typ != TypDokumentu.NOTA_KORYGUJACA
    pokaz_kolumny_vat = typ != TypDokumentu.RACHUNEK
    pokaz_podsumowanie_vat = typ not in TYPY_BEZ_PODSUMOWANIA_VAT

    zaliczka_wplacona_grosze = None
    pozostalo_do_zaplaty_grosze = None
    if typ == TypDokumentu.FAKTURA_KONCOWA and faktura.dokument_powiazany is not None:
        zaliczka_wplacona_grosze = faktura.dokument_powiazany.suma_brutto_grosze
        pozostalo_do_zaplaty_grosze = (
            faktura.suma_brutto_grosze - zaliczka_wplacona_grosze
        )

    return {
        "faktura": faktura,
        "firma": faktura.klient.firma,
        "klient": faktura.klient,
        "tytul_dokumentu": TYTULY_DOKUMENTU[typ],
        "pokaz_tabele_pozycji": pokaz_tabele_pozycji,
        "pokaz_kolumny_vat": pokaz_kolumny_vat,
        "pokaz_podsumowanie_vat": pokaz_podsumowanie_vat,
        "podsumowanie_vat": (
            podsumowanie_wg_stawek(faktura.pozycje) if pokaz_podsumowanie_vat else []
        ),
        "pokaz_dokument_powiazany": faktura.dokument_powiazany is not None,
        "pokaz_przyczyne_korekty": bool(faktura.przyczyna_korekty),
        "zaliczka_wplacona_grosze": zaliczka_wplacona_grosze,
        "pozostalo_do_zaplaty_grosze": pozostalo_do_zaplaty_grosze,
        "logo_uri": _logo_uri(faktura.klient.firma.logo_path),
        **_kontekst_ksef(faktura),
    }


def generuj_pdf_faktury(
    db: Session, faktura_id: int, wariant: str = "klasyczny"
) -> tuple[bytes, str]:
    faktura = _pobierz_fakture_do_pdf(db, faktura_id)
    kontekst = _zbuduj_kontekst(faktura)
    szablon = _jinja_env.get_template(f"warianty/{wariant}.html")
    html = szablon.render(**kontekst)
    pdf_bytes = HTML(string=html, base_url=str(TEMPLATES_DIR)).write_pdf()
    return pdf_bytes, faktura.numer


def _pobierz_oferte_do_pdf(db: Session, oferta_id: int) -> Oferta:
    zapytanie = (
        select(Oferta)
        .options(
            selectinload(Oferta.pozycje),
            joinedload(Oferta.klient).joinedload(Klient.firma),
            joinedload(Oferta.budowa),
        )
        .where(Oferta.id == oferta_id)
    )
    oferta = db.execute(zapytanie).unique().scalar_one_or_none()
    if oferta is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nie znaleziono oferty o podanym id.",
        )
    return oferta


def generuj_pdf_oferty(db: Session, oferta_id: int) -> tuple[bytes, str]:
    """PDF oferty (Faza 24) - NIE dokument ksiegowy, dlatego renderowany z
    dedykowanego, samodzielnego szablonu (app/templates/oferta.html), nie
    przez bazowy.html/warianty (ten ostatni jest napisany wprost pod ksztalt
    Faktury - termin_platnosci/wymaga_mpp/dokument_powiazany/KSeF - i nie ma
    sensu naciagac go pod inny dokument)."""
    oferta = _pobierz_oferte_do_pdf(db, oferta_id)
    kontekst = {
        "oferta": oferta,
        "firma": oferta.klient.firma,
        "klient": oferta.klient,
        "podsumowanie_vat": podsumowanie_wg_stawek(oferta.pozycje),
        "logo_uri": _logo_uri(oferta.klient.firma.logo_path),
    }
    szablon = _jinja_env.get_template("oferta.html")
    html = szablon.render(**kontekst)
    pdf_bytes = HTML(string=html, base_url=str(TEMPLATES_DIR)).write_pdf()
    return pdf_bytes, oferta.numer


def _pobierz_jedyna_firme_do_pdf(db: Session) -> Firma:
    """Appka jest jednostanowiskowa/jednofirmowa (patrz CLAUDE.md) - mirror
    app/services/klienci.py:_pobierz_jedyna_firme, zduplikowane bo ta warstwa
    (pdf.py) nie importuje serwisow innych modulow poza faktury.py."""
    firma = db.execute(select(Firma)).scalars().first()
    if firma is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Brak skonfigurowanej firmy - uzupełnij dane firmy w Ustawieniach.",
        )
    return firma


def _pobierz_dokument_magazynowy_do_pdf(db: Session, dokument_id: int) -> DokumentMagazynowy:
    zapytanie = (
        select(DokumentMagazynowy)
        .options(
            selectinload(DokumentMagazynowy.pozycje).joinedload(
                PozycjaDokumentuMagazynowego.produkt
            ),
            joinedload(DokumentMagazynowy.magazyn_zrodlowy),
            joinedload(DokumentMagazynowy.magazyn_docelowy),
            joinedload(DokumentMagazynowy.kontrahent),
            joinedload(DokumentMagazynowy.budowa),
        )
        .where(DokumentMagazynowy.id == dokument_id)
    )
    dokument = db.execute(zapytanie).unique().scalar_one_or_none()
    if dokument is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nie znaleziono dokumentu magazynowego o podanym id.",
        )
    return dokument


def _zbuduj_kontekst_dokumentu_magazynowego(db: Session, dokument: DokumentMagazynowy) -> dict:
    firma = _pobierz_jedyna_firme_do_pdf(db)
    typ = dokument.typ

    pokaz_strony = typ in TYPY_MAGAZYNOWE_Z_KONTRAHENTEM
    strona_lewa = strona_prawa = None
    strona_lewa_etykieta = strona_prawa_etykieta = None
    if typ == TypDokumentuMagazynowego.WZ:
        # WZ - MY wydajemy towar, wiec "Dostawca" to nasza firma, "Odbiorca"
        # to kontrahent.
        strona_lewa_etykieta, strona_lewa = "Dostawca", firma
        strona_prawa_etykieta, strona_prawa = "Odbiorca", dokument.kontrahent
    elif typ == TypDokumentuMagazynowego.PZ:
        # PZ - MY przyjmujemy towar OD dostawcy, wiec etykiety sa odwrocone
        # wzgledem WZ.
        strona_lewa_etykieta, strona_lewa = "Dostawca", dokument.kontrahent
        strona_prawa_etykieta, strona_prawa = "Odbiorca", firma

    magazyny_pokazywane = []
    if dokument.magazyn_zrodlowy is not None:
        magazyny_pokazywane.append(
            {"etykieta": "Magazyn źródłowy", "magazyn": dokument.magazyn_zrodlowy}
        )
    if dokument.magazyn_docelowy is not None:
        magazyny_pokazywane.append(
            {"etykieta": "Magazyn docelowy", "magazyn": dokument.magazyn_docelowy}
        )

    return {
        "dokument": dokument,
        "firma": firma,
        "tytul_dokumentu": TYTULY_DOKUMENTU_MAGAZYNOWEGO[typ],
        "pokaz_strony": pokaz_strony,
        "strona_lewa_etykieta": strona_lewa_etykieta,
        "strona_lewa": strona_lewa,
        "strona_prawa_etykieta": strona_prawa_etykieta,
        "strona_prawa": strona_prawa,
        "magazyny_pokazywane": magazyny_pokazywane,
        "pokaz_potwierdzenie_odbioru": typ in TYPY_MAGAZYNOWE_Z_POTWIERDZENIEM_ODBIORU,
        "logo_uri": _logo_uri(firma.logo_path),
    }


def generuj_pdf_dokumentu_magazynowego(db: Session, dokument_id: int) -> tuple[bytes, str]:
    dokument = _pobierz_dokument_magazynowy_do_pdf(db, dokument_id)
    kontekst = _zbuduj_kontekst_dokumentu_magazynowego(db, dokument)
    szablon = _jinja_env.get_template("dokument_magazynowy.html")
    html = szablon.render(**kontekst)
    pdf_bytes = HTML(string=html, base_url=str(TEMPLATES_DIR)).write_pdf()
    return pdf_bytes, dokument.numer


def _pobierz_zamowienie_do_dostawcy_do_pdf(db: Session, zamowienie_id: int) -> ZamowienieDoDostawcy:
    zapytanie = (
        select(ZamowienieDoDostawcy)
        .options(
            selectinload(ZamowienieDoDostawcy.pozycje),
            joinedload(ZamowienieDoDostawcy.dostawca),
        )
        .where(ZamowienieDoDostawcy.id == zamowienie_id)
    )
    zamowienie = db.execute(zapytanie).unique().scalar_one_or_none()
    if zamowienie is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nie znaleziono zamówienia do dostawcy o podanym id.",
        )
    return zamowienie


def generuj_pdf_zamowienia_do_dostawcy(db: Session, zamowienie_id: int) -> tuple[bytes, str]:
    zamowienie = _pobierz_zamowienie_do_dostawcy_do_pdf(db, zamowienie_id)
    firma = _pobierz_jedyna_firme_do_pdf(db)
    kontekst = {
        "zamowienie": zamowienie,
        "firma": firma,
        "dostawca": zamowienie.dostawca,
        "logo_uri": _logo_uri(firma.logo_path),
    }
    szablon = _jinja_env.get_template("zamowienie_do_dostawcy.html")
    html = szablon.render(**kontekst)
    pdf_bytes = HTML(string=html, base_url=str(TEMPLATES_DIR)).write_pdf()
    return pdf_bytes, zamowienie.numer
