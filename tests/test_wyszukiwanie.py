"""Globalna wyszukiwarka (Faza 31/32) - zasiane po jednym znanym rekordzie
kazdego typu, `wyszukaj()` musi zwrocic dokladnie oczekiwany element w
odpowiednim koszyku i nic wiecej. Dopasowanie jest WYLACZNIE prefiksowe -
jeden test wprost blokuje przypadkowy powrot do substringu."""

from datetime import date
from decimal import Decimal

from app.models.enums import TypDokumentuMagazynowego
from app.schemas.magazyn import DokumentMagazynowyCreate, PozycjaDokumentuMagazynowegoCreate
from app.services import magazyn_service, wyszukiwanie
from tests.factories import (
    build_budowa,
    build_faktura,
    build_klient,
    build_kontrahent,
    build_magazyn,
    build_oferta,
    build_produkt,
    build_zamowienie_do_dostawcy,
)

DZIS = date(2026, 6, 15)


def test_wyszukaj_fraza_za_krotka_zwraca_puste(db_session, seed_firma):
    build_klient(db_session, nazwa="X")

    wynik = wyszukiwanie.wyszukaj(db_session, "X")

    assert wynik.klienci == []
    assert wynik.faktury == []


def test_wyszukaj_znajduje_fakture_po_prefiksie_numeru(db_session, seed_firma):
    faktura = build_faktura(db_session)

    wynik = wyszukiwanie.wyszukaj(db_session, faktura.numer[:5])

    assert any(f.id == faktura.id for f in wynik.faktury)
    assert wynik.faktury[0].klient_nazwa == faktura.klient.nazwa


def test_wyszukaj_znajduje_oferte_po_prefiksie_numeru(db_session, seed_firma):
    oferta = build_oferta(db_session)

    wynik = wyszukiwanie.wyszukaj(db_session, oferta.numer[:3])

    assert any(o.id == oferta.id for o in wynik.oferty)


def test_wyszukaj_znajduje_dokument_magazynowy_po_prefiksie_numeru(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)
    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.PZ,
            data_dokumentu=DZIS,
            magazyn_docelowy_id=magazyn.id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("1"))],
        ),
    )

    wynik = wyszukiwanie.wyszukaj(db_session, dokument.numer[:3])

    assert any(d.id == dokument.id for d in wynik.dokumenty_magazynowe)


def test_wyszukaj_znajduje_zamowienie_po_prefiksie_numeru(db_session, seed_firma):
    zamowienie = build_zamowienie_do_dostawcy(db_session)

    wynik = wyszukiwanie.wyszukaj(db_session, zamowienie.numer[:3])

    assert any(z.id == zamowienie.id for z in wynik.zamowienia_do_dostawcy)
    assert wynik.zamowienia_do_dostawcy[0].dostawca_nazwa == zamowienie.dostawca.nazwa


def test_wyszukaj_znajduje_klienta_po_prefiksie_nazwy(db_session, seed_firma):
    klient = build_klient(db_session, nazwa="Unikalna Nazwa Klienta ABC")

    wynik = wyszukiwanie.wyszukaj(db_session, "Unikalna Nazwa")

    assert any(k.id == klient.id for k in wynik.klienci)


def test_wyszukaj_znajduje_budowe_po_prefiksie_nazwy(db_session, seed_firma):
    budowa = build_budowa(db_session, nazwa="Osiedle Testowe XYZ")

    wynik = wyszukiwanie.wyszukaj(db_session, "Osiedle Testowe")

    assert any(b.id == budowa.id for b in wynik.budowy)


def test_wyszukaj_substring_w_srodku_nie_pasuje(db_session, seed_firma):
    """Zamyka decyzje 'tylko prefiks' - fraza pasujaca wylacznie w srodku
    nazwy NIE moze nic zwrocic."""
    build_klient(db_session, nazwa="Alfa Kwiatowa Beta")

    wynik = wyszukiwanie.wyszukaj(db_session, "Kwiatowa")

    assert wynik.klienci == []


def test_wyszukaj_case_insensitive(db_session, seed_firma):
    build_klient(db_session, nazwa="Wielka Litera Sp. z o.o.")

    wynik = wyszukiwanie.wyszukaj(db_session, "wielka litera")

    assert len(wynik.klienci) == 1


def test_wyszukaj_limit_na_typ_respektowany(db_session, seed_firma):
    for i in range(10):
        build_budowa(db_session, nazwa=f"Limitowana Budowa {i}")

    wynik = wyszukiwanie.wyszukaj(db_session, "Limitowana Budowa", limit_na_typ=3)

    assert len(wynik.budowy) == 3


def test_wyszukaj_nie_zwraca_niepasujacych_dostawcow(db_session, seed_firma):
    """Kontrolne: dostawca (typ_kontrahenta=dostawca) o INNEJ nazwie nie
    powinien pojawic sie w wynikach dla frazy niepasujacej do niego."""
    build_kontrahent(db_session, nazwa="Zupelnie Inna Firma")
    klient = build_klient(db_session, nazwa="Szukany Prefiks Sp. z o.o.")

    wynik = wyszukiwanie.wyszukaj(db_session, "Szukany Prefiks")

    ids = {k.id for k in wynik.klienci}
    assert ids == {klient.id}
