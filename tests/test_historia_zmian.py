"""Audyt zmian dokumentow (Faza 30) - kazdy z ~13 miejsc wywolania w
app/services/*.py musi zapisac dokladnie jeden wpis HistoriaZmian o
wlasciwym rodzaju zdarzenia, a modul serwisowy/router musi pozostac
strukturalnie niemodyfikowalny (brak usun/aktualizuj)."""

from datetime import date
from decimal import Decimal
from inspect import isfunction

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.api.historia_zmian import router as historia_router
from app.models import HistoriaZmian
from app.models.enums import (
    RodzajZdarzeniaHistorii,
    StatusDokumentuMagazynowego,
    StatusFaktury,
    StatusOferty,
    StatusZamowieniaDoDostawcy,
    StawkaVat,
    TrybBlokadyStanu,
    TypDokumentu,
    TypDokumentuHistorii,
    TypDokumentuMagazynowego,
)
from app.schemas.faktura import FakturaCreate, FakturaUpdate, PozycjaFakturyCreate
from app.schemas.inwentaryzacja import AktualizacjaPozycjiInwentaryzacji, InwentaryzacjaCreate, WpisStanuFaktycznego
from app.schemas.magazyn import (
    DokumentMagazynowyCreate,
    DokumentMagazynowyUpdate,
    PozycjaDokumentuMagazynowegoCreate,
)
from app.schemas.oferta import OfertaCreate, OfertaUpdate, PozycjaOfertyCreate
from app.schemas.zamowienie_do_dostawcy import (
    PozycjaZamowieniaCreate,
    ZamowienieDoDostawcyCreate,
    ZamowienieDoDostawcyUpdate,
)
from app.services import faktury as faktury_service
from app.services import historia_zmian_service
from app.services import inwentaryzacja_service
from app.services import magazyn_service
from app.services import oferty as oferty_service
from app.services import zamowienia_do_dostawcy as zdd_service
from tests.factories import build_klient, build_kontrahent, build_magazyn, build_produkt

DZIS = date(2026, 6, 15)


def _historia(db, typ_dokumentu, dokument_id):
    return historia_zmian_service.lista_historii(db, typ_dokumentu, dokument_id)


def _pozycja_faktury(nazwa="Towar", ilosc="1", cena_netto_grosze=10_000) -> PozycjaFakturyCreate:
    return PozycjaFakturyCreate(
        nazwa=nazwa,
        ilosc=Decimal(ilosc),
        jednostka_miary="szt",
        cena_netto_grosze=cena_netto_grosze,
        stawka_vat=StawkaVat.STAWKA_23,
    )


# --- Faktura ---


def test_utworz_fakture_logs_utworzenie(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = faktury_service.utworz_fakture(
        db_session,
        FakturaCreate(
            klient_id=klient.id,
            data_wystawienia=DZIS,
            data_sprzedazy=DZIS,
            pozycje=[_pozycja_faktury()],
        ),
    )

    wpisy = _historia(db_session, TypDokumentuHistorii.FAKTURA, faktura.id)
    assert len(wpisy) == 1
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.UTWORZENIE
    assert faktura.numer in wpisy[0].opis


def test_aktualizuj_fakture_logs_edycja(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = faktury_service.utworz_fakture(
        db_session,
        FakturaCreate(
            klient_id=klient.id, data_wystawienia=DZIS, data_sprzedazy=DZIS, pozycje=[_pozycja_faktury()]
        ),
    )

    faktury_service.aktualizuj_fakture(
        db_session, faktura.id, FakturaUpdate(przyczyna_korekty=None, pozycje=[_pozycja_faktury(ilosc="2")])
    )

    wpisy = _historia(db_session, TypDokumentuHistorii.FAKTURA, faktura.id)
    assert [w.rodzaj_zdarzenia for w in wpisy] == [
        RodzajZdarzeniaHistorii.EDYCJA,
        RodzajZdarzeniaHistorii.UTWORZENIE,
    ]


def test_zmien_status_faktury_logs_zmiana_statusu(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = faktury_service.utworz_fakture(
        db_session,
        FakturaCreate(
            klient_id=klient.id, data_wystawienia=DZIS, data_sprzedazy=DZIS, pozycje=[_pozycja_faktury()]
        ),
    )

    faktury_service.zmien_status_faktury(db_session, faktura.id, StatusFaktury.WYSTAWIONA)

    wpisy = _historia(db_session, TypDokumentuHistorii.FAKTURA, faktura.id)
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.ZMIANA_STATUSU
    assert "robocza" in wpisy[0].opis and "wystawiona" in wpisy[0].opis


def test_zmien_status_faktury_anulowana_logs_anulowanie(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = faktury_service.utworz_fakture(
        db_session,
        FakturaCreate(
            klient_id=klient.id, data_wystawienia=DZIS, data_sprzedazy=DZIS, pozycje=[_pozycja_faktury()]
        ),
    )

    faktury_service.zmien_status_faktury(db_session, faktura.id, StatusFaktury.ANULOWANA)

    wpisy = _historia(db_session, TypDokumentuHistorii.FAKTURA, faktura.id)
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.ANULOWANIE


def test_zmien_status_faktury_no_op_does_not_log(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = faktury_service.utworz_fakture(
        db_session,
        FakturaCreate(
            klient_id=klient.id, data_wystawienia=DZIS, data_sprzedazy=DZIS, pozycje=[_pozycja_faktury()]
        ),
    )

    faktury_service.zmien_status_faktury(db_session, faktura.id, faktura.status)

    wpisy = _historia(db_session, TypDokumentuHistorii.FAKTURA, faktura.id)
    assert len(wpisy) == 1  # tylko UTWORZENIE, brak drugiego wpisu


# --- DokumentMagazynowy ---


def test_utworz_dokument_magazynowy_logs_utworzenie(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)

    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.PZ,
            data_dokumentu=DZIS,
            magazyn_docelowy_id=magazyn.id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("10"))],
        ),
    )

    wpisy = _historia(db_session, TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY, dokument.id)
    assert len(wpisy) == 1
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.UTWORZENIE


def test_aktualizuj_dokument_magazynowy_logs_stara_do_nowej_ilosci(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session, nazwa="Cement 25kg", jednostka_miary="szt")
    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.PZ,
            data_dokumentu=DZIS,
            magazyn_docelowy_id=magazyn.id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("10"))],
        ),
    )

    magazyn_service.aktualizuj_dokument_magazynowy(
        db_session,
        dokument.id,
        DokumentMagazynowyUpdate(
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("15"))]
        ),
    )

    wpisy = _historia(db_session, TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY, dokument.id)
    wpis_edycji = next(w for w in wpisy if w.rodzaj_zdarzenia == RodzajZdarzeniaHistorii.EDYCJA)
    assert "Cement 25kg: 10.000 → 15 szt" in wpis_edycji.opis


def test_zatwierdz_dokument_magazynowy_logs_zatwierdzenie(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)
    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.PZ,
            data_dokumentu=DZIS,
            magazyn_docelowy_id=magazyn.id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("10"))],
        ),
    )

    magazyn_service.zatwierdz_dokument_magazynowy(db_session, dokument.id)

    wpisy = _historia(db_session, TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY, dokument.id)
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.ZATWIERDZENIE


def test_utworz_dokument_magazynowy_commit_false_visible_then_rolled_back(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)

    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.PZ,
            data_dokumentu=DZIS,
            magazyn_docelowy_id=magazyn.id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("10"))],
        ),
        commit=False,
    )
    assert len(_historia(db_session, TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY, dokument.id)) == 1

    db_session.rollback()

    assert _historia(db_session, TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY, dokument.id) == []


# --- Oferta ---


def test_utworz_oferte_logs_utworzenie(db_session, seed_firma):
    klient = build_klient(db_session)
    oferta = oferty_service.utworz_oferte(
        db_session,
        OfertaCreate(
            klient_id=klient.id,
            data_wystawienia=DZIS,
            data_waznosci=DZIS,
            pozycje=[PozycjaOfertyCreate(nazwa="Usluga", ilosc=Decimal("1"), jednostka_miary="szt", cena_netto_grosze=10_000, stawka_vat=StawkaVat.STAWKA_23)],
        ),
    )

    wpisy = _historia(db_session, TypDokumentuHistorii.OFERTA, oferta.id)
    assert len(wpisy) == 1
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.UTWORZENIE


def test_aktualizuj_oferte_logs_edycja(db_session, seed_firma):
    klient = build_klient(db_session)
    oferta = oferty_service.utworz_oferte(
        db_session,
        OfertaCreate(
            klient_id=klient.id,
            data_wystawienia=DZIS,
            data_waznosci=DZIS,
            pozycje=[PozycjaOfertyCreate(nazwa="Usluga", ilosc=Decimal("1"), jednostka_miary="szt", cena_netto_grosze=10_000, stawka_vat=StawkaVat.STAWKA_23)],
        ),
    )

    oferty_service.aktualizuj_oferte(db_session, oferta.id, OfertaUpdate(warunki_handlowe="Nowe warunki"))

    wpisy = _historia(db_session, TypDokumentuHistorii.OFERTA, oferta.id)
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.EDYCJA


def test_zmien_status_oferty_logs_zmiana_statusu_literalnie(db_session, seed_firma):
    """Decyzja z planu (potwierdzona przez uzytkownika): kazda zmiana statusu
    Oferty loguje sie jako zwykle ZMIANA_STATUSU, bez interpretacji
    semantycznej ODRZUCONA/ZAAKCEPTOWANA jako anulowanie/zatwierdzenie."""
    klient = build_klient(db_session)
    oferta = oferty_service.utworz_oferte(
        db_session,
        OfertaCreate(
            klient_id=klient.id,
            data_wystawienia=DZIS,
            data_waznosci=DZIS,
            pozycje=[PozycjaOfertyCreate(nazwa="Usluga", ilosc=Decimal("1"), jednostka_miary="szt", cena_netto_grosze=10_000, stawka_vat=StawkaVat.STAWKA_23)],
        ),
    )

    oferty_service.zmien_status_oferty(db_session, oferta.id, StatusOferty.ODRZUCONA)

    wpisy = _historia(db_session, TypDokumentuHistorii.OFERTA, oferta.id)
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.ZMIANA_STATUSU


# --- ZamowienieDoDostawcy ---


def test_utworz_zamowienie_logs_utworzenie(db_session, seed_firma):
    dostawca = build_kontrahent(db_session)
    zamowienie = zdd_service.utworz_zamowienie(
        db_session,
        ZamowienieDoDostawcyCreate(
            dostawca_id=dostawca.id,
            data_wystawienia=DZIS,
            termin_realizacji=DZIS,
            pozycje=[PozycjaZamowieniaCreate(nazwa="Towar", ilosc=Decimal("1"), jednostka_miary="szt", cena_netto_grosze=10_000, stawka_vat=StawkaVat.STAWKA_23)],
        ),
    )

    wpisy = _historia(db_session, TypDokumentuHistorii.ZAMOWIENIE_DO_DOSTAWCY, zamowienie.id)
    assert len(wpisy) == 1
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.UTWORZENIE


def test_aktualizuj_zamowienie_logs_edycja(db_session, seed_firma):
    dostawca = build_kontrahent(db_session)
    zamowienie = zdd_service.utworz_zamowienie(
        db_session,
        ZamowienieDoDostawcyCreate(
            dostawca_id=dostawca.id,
            data_wystawienia=DZIS,
            termin_realizacji=DZIS,
            pozycje=[PozycjaZamowieniaCreate(nazwa="Towar", ilosc=Decimal("1"), jednostka_miary="szt", cena_netto_grosze=10_000, stawka_vat=StawkaVat.STAWKA_23)],
        ),
    )

    zdd_service.aktualizuj_zamowienie(db_session, zamowienie.id, ZamowienieDoDostawcyUpdate(miejsce_dostawy="Magazyn 2"))

    wpisy = _historia(db_session, TypDokumentuHistorii.ZAMOWIENIE_DO_DOSTAWCY, zamowienie.id)
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.EDYCJA


def test_zmien_status_zamowienia_anulowane_logs_anulowanie(db_session, seed_firma):
    dostawca = build_kontrahent(db_session)
    zamowienie = zdd_service.utworz_zamowienie(
        db_session,
        ZamowienieDoDostawcyCreate(
            dostawca_id=dostawca.id,
            data_wystawienia=DZIS,
            termin_realizacji=DZIS,
            pozycje=[PozycjaZamowieniaCreate(nazwa="Towar", ilosc=Decimal("1"), jednostka_miary="szt", cena_netto_grosze=10_000, stawka_vat=StawkaVat.STAWKA_23)],
        ),
    )

    zdd_service.zmien_status_zamowienia(db_session, zamowienie.id, StatusZamowieniaDoDostawcy.ANULOWANE)

    wpisy = _historia(db_session, TypDokumentuHistorii.ZAMOWIENIE_DO_DOSTAWCY, zamowienie.id)
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.ANULOWANIE


def test_zmien_status_zamowienia_wyslane_logs_zmiana_statusu(db_session, seed_firma):
    dostawca = build_kontrahent(db_session)
    zamowienie = zdd_service.utworz_zamowienie(
        db_session,
        ZamowienieDoDostawcyCreate(
            dostawca_id=dostawca.id,
            data_wystawienia=DZIS,
            termin_realizacji=DZIS,
            pozycje=[PozycjaZamowieniaCreate(nazwa="Towar", ilosc=Decimal("1"), jednostka_miary="szt", cena_netto_grosze=10_000, stawka_vat=StawkaVat.STAWKA_23)],
        ),
    )

    zdd_service.zmien_status_zamowienia(db_session, zamowienie.id, StatusZamowieniaDoDostawcy.WYSLANE)

    wpisy = _historia(db_session, TypDokumentuHistorii.ZAMOWIENIE_DO_DOSTAWCY, zamowienie.id)
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.ZMIANA_STATUSU


# --- Inwentaryzacja ---


def _wprowadz_stan(db, magazyn_id, produkt_id, ilosc) -> None:
    magazyn_service.utworz_dokument_magazynowy(
        db,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.PZ,
            data_dokumentu=DZIS,
            magazyn_docelowy_id=magazyn_id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt_id, ilosc=Decimal(str(ilosc)))],
        ),
    )


def test_otworz_inwentaryzacje_logs_utworzenie(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    build_produkt(db_session)

    inwentaryzacja = inwentaryzacja_service.otworz_inwentaryzacje(db_session, InwentaryzacjaCreate(magazyn_id=magazyn.id))

    wpisy = _historia(db_session, TypDokumentuHistorii.INWENTARYZACJA, inwentaryzacja.id)
    assert len(wpisy) == 1
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.UTWORZENIE


def test_zapisz_pozycje_logs_edycja(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)
    _wprowadz_stan(db_session, magazyn.id, produkt.id, 10)
    inwentaryzacja = inwentaryzacja_service.otworz_inwentaryzacje(db_session, InwentaryzacjaCreate(magazyn_id=magazyn.id))

    inwentaryzacja_service.zapisz_pozycje(
        db_session,
        inwentaryzacja.id,
        AktualizacjaPozycjiInwentaryzacji(pozycje=[WpisStanuFaktycznego(produkt_id=produkt.id, stan_faktyczny=Decimal("9"))]),
    )

    wpisy = _historia(db_session, TypDokumentuHistorii.INWENTARYZACJA, inwentaryzacja.id)
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.EDYCJA


def test_zamknij_inwentaryzacje_logs_zatwierdzenie_i_dokumenty_magazynowe(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt_a = build_produkt(db_session, nazwa="Produkt A")
    produkt_b = build_produkt(db_session, nazwa="Produkt B")
    _wprowadz_stan(db_session, magazyn.id, produkt_a.id, 10)
    _wprowadz_stan(db_session, magazyn.id, produkt_b.id, 5)
    inwentaryzacja = inwentaryzacja_service.otworz_inwentaryzacje(db_session, InwentaryzacjaCreate(magazyn_id=magazyn.id))
    inwentaryzacja_service.zapisz_pozycje(
        db_session,
        inwentaryzacja.id,
        AktualizacjaPozycjiInwentaryzacji(
            pozycje=[
                WpisStanuFaktycznego(produkt_id=produkt_a.id, stan_faktyczny=Decimal("6")),  # niedobor -> RW
                WpisStanuFaktycznego(produkt_id=produkt_b.id, stan_faktyczny=Decimal("8")),  # nadwyzka -> PW
            ]
        ),
    )

    zamknieta, dokumenty, _ = inwentaryzacja_service.zamknij_inwentaryzacje(db_session, inwentaryzacja.id)

    wpisy_spisu = _historia(db_session, TypDokumentuHistorii.INWENTARYZACJA, zamknieta.id)
    assert wpisy_spisu[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.ZATWIERDZENIE
    assert "2 dokument" in wpisy_spisu[0].opis

    assert len(dokumenty) == 2
    for dokument in dokumenty:
        wpisy_dokumentu = _historia(db_session, TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY, dokument.id)
        assert len(wpisy_dokumentu) == 1
        assert wpisy_dokumentu[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.UTWORZENIE


# --- Wykonawca (Firma.przygotowal) ---


def test_wykonawca_none_gdy_pole_niepodane(db_session, seed_firma):
    assert seed_firma.przygotowal is None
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

    wpisy = _historia(db_session, TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY, dokument.id)
    assert wpisy[0].wykonawca is None


def test_wykonawca_odczytywany_z_firmy(db_session, seed_firma):
    seed_firma.przygotowal = "Jan Kowalski"
    db_session.commit()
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

    wpisy = _historia(db_session, TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY, dokument.id)
    assert wpisy[0].wykonawca == "Jan Kowalski"


# --- Wysylka mailem (Faza 31) ---


def test_wyslanie_email_loguje_wpis_historii(db_session, seed_firma, monkeypatch):
    """Domyka macierz "jeden test na osiagalne zdarzenie" o RodzajZdarzeniaHistorii.WYSLANIE_EMAIL -
    szczegolowe przypadki brzegowe (brak adresu, blad SMTP, PW bez kontrahenta)
    sa w tests/test_wysylka_email_dokumentow.py, tu tylko potwierdzenie ze
    zdarzenie faktycznie trafia do historii z odpowiednim rodzajem."""
    from app.services import wysylka_email_dokumentow

    monkeypatch.setattr(
        wysylka_email_dokumentow, "wyslij_email", lambda *a, **kw: None
    )
    klient = build_klient(db_session)
    klient.email = "test@przyklad.pl"
    db_session.commit()
    faktura = faktury_service.utworz_fakture(
        db_session,
        FakturaCreate(
            klient_id=klient.id, data_wystawienia=DZIS, data_sprzedazy=DZIS, pozycje=[_pozycja_faktury()]
        ),
    )

    wynik = wysylka_email_dokumentow.wyslij_fakture_email(db_session, faktura.id, None)

    assert wynik.powodzenie is True
    wpisy = _historia(db_session, TypDokumentuHistorii.FAKTURA, faktura.id)
    assert wpisy[0].rodzaj_zdarzenia == RodzajZdarzeniaHistorii.WYSLANIE_EMAIL


# --- Niemodyfikowalnosc ---


def test_historia_zmian_service_exposes_only_zapisz_i_lista():
    publiczne = {
        nazwa
        for nazwa, wartosc in vars(historia_zmian_service).items()
        if isfunction(wartosc) and not nazwa.startswith("_") and wartosc.__module__ == historia_zmian_service.__name__
    }
    assert publiczne == {"zapisz_wpis", "lista_historii"}


def test_historia_zmian_router_only_allows_get():
    for trasa in historia_router.routes:
        assert trasa.methods <= {"GET", "HEAD"}


def test_historia_zmian_endpoint_rejects_write_methods(client, seed_firma):
    assert client.post("/historia-zmian").status_code == 405
    assert client.put("/historia-zmian").status_code == 405
    assert client.delete("/historia-zmian").status_code == 405
