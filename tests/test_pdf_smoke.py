"""Test dymny generowania PDF: dla kazdego typu dokumentu appka potrafi
wygenerowac wydruk (bez wyjatku, niepusty plik PDF), w tym na danych
brzegowych (polskie znaki, dlugie nazwy, wiele pozycji, brak opcjonalnych
pol). Nie sprawdzamy tresci wizualnej PDF-a - to test dymny, nie regresja
wizualna."""

from datetime import date, timedelta
from decimal import Decimal

from app.models.enums import StawkaVat, TypDokumentu, TypDokumentuMagazynowego, TypKontrahenta
from app.schemas.faktura import FakturaCreate, PozycjaFakturyCreate
from app.schemas.magazyn import DokumentMagazynowyCreate, PozycjaDokumentuMagazynowegoCreate
from app.schemas.oferta import OfertaCreate, PozycjaOfertyCreate
from app.schemas.zamowienie_do_dostawcy import PozycjaZamowieniaCreate, ZamowienieDoDostawcyCreate
from app.services import faktury as faktury_service
from app.services import magazyn_service, oferty as oferty_service, pdf, zamowienia_do_dostawcy as zdd_service
from tests.factories import build_klient, build_kontrahent, build_magazyn, build_produkt

DZIS = date(2026, 6, 15)


def _pozycja_faktury(nazwa="Pozycja", ilosc="1", cena=10_000, stawka=StawkaVat.STAWKA_23):
    return PozycjaFakturyCreate(
        nazwa=nazwa, ilosc=Decimal(str(ilosc)), jednostka_miary="szt", cena_netto_grosze=cena, stawka_vat=stawka
    )


def _utworz_fakture(db, klient_id, typ, **kwargs):
    kwargs.setdefault("data_wystawienia", DZIS)
    kwargs.setdefault("data_sprzedazy", DZIS)
    return faktury_service.utworz_fakture(db, FakturaCreate(typ_dokumentu=typ, klient_id=klient_id, **kwargs))


def _assert_wyglada_jak_pdf(pdf_bytes: bytes) -> None:
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 500


def test_generuj_pdf_faktury_vat(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = _utworz_fakture(db_session, klient.id, TypDokumentu.FAKTURA_VAT, pozycje=[_pozycja_faktury()])
    pdf_bytes, numer = pdf.generuj_pdf_faktury(db_session, faktura.id)
    _assert_wyglada_jak_pdf(pdf_bytes)
    assert numer == faktura.numer


def test_generuj_pdf_faktury_proforma(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = _utworz_fakture(db_session, klient.id, TypDokumentu.PROFORMA, pozycje=[_pozycja_faktury()])
    pdf_bytes, _ = pdf.generuj_pdf_faktury(db_session, faktura.id)
    _assert_wyglada_jak_pdf(pdf_bytes)


def test_generuj_pdf_rachunku_tylko_zw(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = _utworz_fakture(
        db_session,
        klient.id,
        TypDokumentu.RACHUNEK,
        pozycje=[_pozycja_faktury(stawka=StawkaVat.ZW)],
    )
    pdf_bytes, _ = pdf.generuj_pdf_faktury(db_session, faktura.id)
    _assert_wyglada_jak_pdf(pdf_bytes)


def test_generuj_pdf_faktury_koncowej_z_zaliczkowa(db_session, seed_firma):
    klient = build_klient(db_session)
    zaliczkowa = _utworz_fakture(
        db_session, klient.id, TypDokumentu.FAKTURA_ZALICZKOWA, pozycje=[_pozycja_faktury(cena=50_000)]
    )
    koncowa = _utworz_fakture(
        db_session,
        klient.id,
        TypDokumentu.FAKTURA_KONCOWA,
        pozycje=[_pozycja_faktury(cena=200_000)],
        dokument_powiazany_id=zaliczkowa.id,
    )
    pdf_bytes, _ = pdf.generuj_pdf_faktury(db_session, koncowa.id)
    _assert_wyglada_jak_pdf(pdf_bytes)


def test_generuj_pdf_faktury_korygujacej(db_session, seed_firma):
    klient = build_klient(db_session)
    oryginalna = _utworz_fakture(db_session, klient.id, TypDokumentu.FAKTURA_VAT, pozycje=[_pozycja_faktury()])
    korekta = _utworz_fakture(
        db_session,
        klient.id,
        TypDokumentu.FAKTURA_KORYGUJACA,
        pozycje=[_pozycja_faktury(cena=8_000)],
        dokument_powiazany_id=oryginalna.id,
        przyczyna_korekty="Pomylka w cenie jednostkowej",
    )
    pdf_bytes, _ = pdf.generuj_pdf_faktury(db_session, korekta.id)
    _assert_wyglada_jak_pdf(pdf_bytes)


def test_generuj_pdf_noty_korygujacej_bez_pozycji(db_session, seed_firma):
    klient = build_klient(db_session)
    oryginalna = _utworz_fakture(db_session, klient.id, TypDokumentu.FAKTURA_VAT, pozycje=[_pozycja_faktury()])
    nota = _utworz_fakture(
        db_session,
        klient.id,
        TypDokumentu.NOTA_KORYGUJACA,
        pozycje=[],
        dokument_powiazany_id=oryginalna.id,
        przyczyna_korekty="Bledny adres nabywcy",
    )
    pdf_bytes, _ = pdf.generuj_pdf_faktury(db_session, nota.id)
    _assert_wyglada_jak_pdf(pdf_bytes)


def test_generuj_pdf_faktury_polskie_znaki_dlugie_nazwy_wiele_pozycji(db_session, seed_firma):
    klient = build_klient(db_session, nazwa="Żółć Sp. z o.o. - Świętokrzyska 12, Łódź")
    dluga_nazwa = "Śrubokręt precyzyjny z końcówką krzyżakową PH2 " + "ą" * 200
    pozycje = [_pozycja_faktury(nazwa=dluga_nazwa, cena=1)] + [
        _pozycja_faktury(nazwa=f"Pozycja nr {i} - żółw, gęś, źdźbło", ilosc="1.5", cena=1234 + i)
        for i in range(50)
    ]
    faktura = _utworz_fakture(db_session, klient.id, TypDokumentu.FAKTURA_VAT, pozycje=pozycje)
    pdf_bytes, _ = pdf.generuj_pdf_faktury(db_session, faktura.id)
    _assert_wyglada_jak_pdf(pdf_bytes)


def test_generuj_pdf_oferty(db_session, seed_firma):
    klient = build_klient(db_session)
    oferta = oferty_service.utworz_oferte(
        db_session,
        OfertaCreate(
            klient_id=klient.id,
            data_wystawienia=DZIS,
            data_waznosci=DZIS + timedelta(days=30),
            pozycje=[
                PozycjaOfertyCreate(
                    nazwa="Usługa doradcza", ilosc=Decimal("1"), jednostka_miary="szt", cena_netto_grosze=50_000,
                    stawka_vat=StawkaVat.STAWKA_23,
                )
            ],
        ),
    )
    pdf_bytes, numer = pdf.generuj_pdf_oferty(db_session, oferta.id)
    _assert_wyglada_jak_pdf(pdf_bytes)
    assert numer == oferta.numer


def _dokument_magazynowy(db, typ, *, zrodlowy=None, docelowy=None, kontrahent_id=None, ilosc="5"):
    produkt = build_produkt(db)
    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db,
        DokumentMagazynowyCreate(
            typ=typ,
            data_dokumentu=DZIS,
            magazyn_zrodlowy_id=zrodlowy,
            magazyn_docelowy_id=docelowy,
            kontrahent_id=kontrahent_id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal(ilosc))],
        ),
    )
    return dokument


def test_generuj_pdf_dokumentu_magazynowego_wz_z_kontrahentem(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    kontrahent = build_kontrahent(db_session, typ_kontrahenta=TypKontrahenta.KLIENT)
    # Tryb domyslny (ostrzegaj) pozwala WZ zejsc ponizej zera - dla samego
    # testu dymnego generowania PDF nie ma potrzeby wczesniej wprowadzac stanu.
    dokument = _dokument_magazynowy(
        db_session, TypDokumentuMagazynowego.WZ, zrodlowy=magazyn.id, kontrahent_id=kontrahent.id
    )
    pdf_bytes, numer = pdf.generuj_pdf_dokumentu_magazynowego(db_session, dokument.id)
    _assert_wyglada_jak_pdf(pdf_bytes)
    assert numer == dokument.numer


def test_generuj_pdf_dokumentu_magazynowego_pz_z_dostawca(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    dostawca = build_kontrahent(db_session, typ_kontrahenta=TypKontrahenta.DOSTAWCA)
    dokument = _dokument_magazynowy(
        db_session, TypDokumentuMagazynowego.PZ, docelowy=magazyn.id, kontrahent_id=dostawca.id
    )
    pdf_bytes, _ = pdf.generuj_pdf_dokumentu_magazynowego(db_session, dokument.id)
    _assert_wyglada_jak_pdf(pdf_bytes)


def test_generuj_pdf_dokumentu_magazynowego_pw_bez_kontrahenta(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    dokument = _dokument_magazynowy(db_session, TypDokumentuMagazynowego.PW, docelowy=magazyn.id)
    pdf_bytes, _ = pdf.generuj_pdf_dokumentu_magazynowego(db_session, dokument.id)
    _assert_wyglada_jak_pdf(pdf_bytes)


def test_generuj_pdf_dokumentu_magazynowego_rw_bez_kontrahenta(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    dokument = _dokument_magazynowy(db_session, TypDokumentuMagazynowego.RW, zrodlowy=magazyn.id, ilosc="1")
    pdf_bytes, _ = pdf.generuj_pdf_dokumentu_magazynowego(db_session, dokument.id)
    _assert_wyglada_jak_pdf(pdf_bytes)


def test_generuj_pdf_dokumentu_magazynowego_mm_bez_zewnetrznej_strony(db_session, seed_firma):
    magazyn_a = build_magazyn(db_session, nazwa="Magazyn A")
    magazyn_b = build_magazyn(db_session, nazwa="Magazyn B")
    produkt = build_produkt(db_session)
    magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.PZ,
            data_dokumentu=DZIS,
            magazyn_docelowy_id=magazyn_a.id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("10"))],
        ),
    )
    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.MM,
            data_dokumentu=DZIS,
            magazyn_zrodlowy_id=magazyn_a.id,
            magazyn_docelowy_id=magazyn_b.id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("3"))],
        ),
    )
    pdf_bytes, _ = pdf.generuj_pdf_dokumentu_magazynowego(db_session, dokument.id)
    _assert_wyglada_jak_pdf(pdf_bytes)


def test_generuj_pdf_zamowienia_do_dostawcy(db_session, seed_firma):
    dostawca = build_kontrahent(db_session, typ_kontrahenta=TypKontrahenta.DOSTAWCA)
    zamowienie = zdd_service.utworz_zamowienie(
        db_session,
        ZamowienieDoDostawcyCreate(
            dostawca_id=dostawca.id,
            data_wystawienia=DZIS,
            termin_realizacji=DZIS + timedelta(days=14),
            pozycje=[
                PozycjaZamowieniaCreate(
                    nazwa="Cegła klinkierowa", ilosc=Decimal("1000"), jednostka_miary="szt",
                    cena_netto_grosze=250, stawka_vat=StawkaVat.STAWKA_23,
                )
            ],
        ),
    )
    pdf_bytes, numer = pdf.generuj_pdf_zamowienia_do_dostawcy(db_session, zamowienie.id)
    _assert_wyglada_jak_pdf(pdf_bytes)
    assert numer == zamowienie.numer
