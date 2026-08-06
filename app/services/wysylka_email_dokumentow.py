"""Wysylka dokumentow mailem (Faza 31) - rozszerza mechanizm SMTP z Fazy 23
(app/services/email_service.py, dotad uzywany tylko przez przypomnienia o
platnosci) na faktury/oferty/dokumenty magazynowe/ZDD, kazdy z PDF-em w
zalaczniku. Jedna wspoldzielona funkcja `_wyslij` + cztery cienkie funkcje
publiczne (jedna per typ dokumentu) - roznia sie wylacznie tym, JAK pobrac
dokument/PDF/domyslny adres odbiorcy, reszta (szablon, wysylka, log audytu)
jest identyczna.

Bledy SMTP (`BladEmail`) NIE sa przepuszczane dalej jako wyjatek - zwracane
jako `WyslijEmailOut(powodzenie=False, ...)`, mirror miekkiego wzorca
`przypomnienia_service.wyslij_przypomnienia` (nie twardego jak
ksef_service, gdzie pojedyncza wysylka faktycznie MUSI sie udac)."""

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.enums import RodzajZdarzeniaHistorii, TypDokumentuHistorii
from app.schemas.wysylka_email import WyslijEmailOut
from app.services import faktury as faktury_service
from app.services import firma as firma_service
from app.services import historia_zmian_service
from app.services import magazyn_service
from app.services import oferty as oferty_service
from app.services import pdf as pdf_service
from app.services import zamowienia_do_dostawcy as zdd_service
from app.services.email_service import BladEmail, Zalacznik, wyslij_email
from app.services.szablony_email import renderuj

ETYKIETY_TYPU_DOKUMENTU: dict[TypDokumentuHistorii, str] = {
    TypDokumentuHistorii.FAKTURA: "Faktura",
    TypDokumentuHistorii.OFERTA: "Oferta",
    TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY: "Dokument magazynowy",
    TypDokumentuHistorii.ZAMOWIENIE_DO_DOSTAWCY: "Zamówienie do dostawcy",
}

DOMYSLNY_TEMAT = "{typ_dokumentu} {numer_dokumentu} od {nazwa_firmy}"
DOMYSLNA_TRESC = (
    "Szanowni Państwo,\n\n"
    "w załączniku przesyłamy dokument: {typ_dokumentu} {numer_dokumentu}.\n\n"
    "Z poważaniem,\n"
    "{nazwa_firmy}"
)


def _wyslij(
    db: Session,
    typ: TypDokumentuHistorii,
    dokument_id: int,
    numer: str,
    nazwa_kontrahenta: str | None,
    adres_domyslny: str | None,
    adres_do: str | None,
    pdf_bytes: bytes,
) -> WyslijEmailOut:
    adres = (adres_do or "").strip() or adres_domyslny
    if not adres:
        return WyslijEmailOut(
            powodzenie=False,
            komunikat="Brak adresu e-mail odbiorcy - wpisz adres ręcznie przed wysyłką.",
        )

    firma = firma_service.pobierz_firme(db)
    tytul = ETYKIETY_TYPU_DOKUMENTU[typ]
    kontekst = {
        "typ_dokumentu": tytul,
        "numer_dokumentu": numer,
        "nazwa_firmy": firma.nazwa,
        "nazwa_kontrahenta": nazwa_kontrahenta or "",
    }
    temat, tresc = renderuj(
        firma.wysylka_dokumentu_szablon_temat,
        firma.wysylka_dokumentu_szablon_tresc,
        DOMYSLNY_TEMAT,
        DOMYSLNA_TRESC,
        kontekst,
    )

    nazwa_zalacznika = f"{numer.replace('/', '_')}.pdf"
    try:
        wyslij_email(
            adres, temat, tresc,
            zalaczniki=[Zalacznik(nazwa_zalacznika, pdf_bytes, "application/pdf")],
        )
    except BladEmail as e:
        return WyslijEmailOut(powodzenie=False, komunikat=str(e))

    historia_zmian_service.zapisz_wpis(
        db, typ, dokument_id, RodzajZdarzeniaHistorii.WYSLANIE_EMAIL,
        f"Wysłano {tytul.lower()} {numer} e-mailem na adres {adres}.",
    )
    db.commit()
    return WyslijEmailOut(powodzenie=True, komunikat=f"Wysłano na adres {adres}.")


def wyslij_fakture_email(db: Session, faktura_id: int, adres_do: str | None) -> WyslijEmailOut:
    faktura = faktury_service.pobierz_fakture(db, faktura_id)
    pdf_bytes, numer = pdf_service.generuj_pdf_faktury(db, faktura_id)
    return _wyslij(
        db, TypDokumentuHistorii.FAKTURA, faktura_id, numer,
        faktura.klient.nazwa, faktura.klient.email, adres_do, pdf_bytes,
    )


def wyslij_oferte_email(db: Session, oferta_id: int, adres_do: str | None) -> WyslijEmailOut:
    oferta = oferty_service.pobierz_oferte(db, oferta_id)
    pdf_bytes, numer = pdf_service.generuj_pdf_oferty(db, oferta_id)
    return _wyslij(
        db, TypDokumentuHistorii.OFERTA, oferta_id, numer,
        oferta.klient.nazwa, oferta.klient.email, adres_do, pdf_bytes,
    )


def wyslij_dokument_magazynowy_email(
    db: Session, dokument_id: int, adres_do: str | None
) -> WyslijEmailOut:
    dokument = magazyn_service.pobierz_dokument_magazynowy(db, dokument_id)
    if dokument.kontrahent_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Ten dokument nie ma przypisanego kontrahenta - wysyłka mailem "
                "jest dostępna tylko dla dokumentów PZ/WZ."
            ),
        )
    pdf_bytes, numer = pdf_service.generuj_pdf_dokumentu_magazynowego(db, dokument_id)
    return _wyslij(
        db, TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY, dokument_id, numer,
        dokument.kontrahent.nazwa, dokument.kontrahent.email, adres_do, pdf_bytes,
    )


def wyslij_zamowienie_email(
    db: Session, zamowienie_id: int, adres_do: str | None
) -> WyslijEmailOut:
    zamowienie = zdd_service.pobierz_zamowienie(db, zamowienie_id)
    pdf_bytes, numer = pdf_service.generuj_pdf_zamowienia_do_dostawcy(db, zamowienie_id)
    return _wyslij(
        db, TypDokumentuHistorii.ZAMOWIENIE_DO_DOSTAWCY, zamowienie_id, numer,
        zamowienie.dostawca.nazwa, zamowienie.dostawca.email, adres_do, pdf_bytes,
    )
