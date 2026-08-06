"""Wysylka dokumentow mailem (Faza 31) - jeden test sukcesu na typ dokumentu
(zalacznik niepusty, wpis historia_zmian z WYSLANIE_EMAIL powstaje), plus
przypadki brzegowe: brak adresu, blad SMTP (miekkie niepowodzenie - NIE
wyjatek), PW bez kontrahenta (twardy blad 400), i szablon z niestandardowym
placeholderem. Zero prawdziwych polaczen SMTP - `email_service.wyslij_email`
jest zawsze monkeypatch'owany."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models.enums import RodzajZdarzeniaHistorii, TypDokumentuHistorii, TypDokumentuMagazynowego
from app.schemas.magazyn import DokumentMagazynowyCreate, PozycjaDokumentuMagazynowegoCreate
from app.services import historia_zmian_service, magazyn_service, wysylka_email_dokumentow
from app.services.email_service import BladEmail
from app.services.szablony_email import renderuj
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


def _monkeypatch_wysylka_sukces(monkeypatch, wywolania: list):
    def fake_wyslij_email(do, temat, tresc, zalaczniki=None):
        wywolania.append({"do": do, "temat": temat, "tresc": tresc, "zalaczniki": zalaczniki})

    monkeypatch.setattr(wysylka_email_dokumentow, "wyslij_email", fake_wyslij_email)


def _monkeypatch_wysylka_blad(monkeypatch, komunikat: str = "Serwer SMTP nie odpowiada."):
    def fake_wyslij_email(do, temat, tresc, zalaczniki=None):
        raise BladEmail(komunikat)

    monkeypatch.setattr(wysylka_email_dokumentow, "wyslij_email", fake_wyslij_email)


def test_wyslij_fakture_email_sukces(db_session, seed_firma, monkeypatch):
    wywolania: list = []
    _monkeypatch_wysylka_sukces(monkeypatch, wywolania)
    klient = build_klient(db_session)
    klient.email = "klient@przyklad.pl"
    db_session.commit()
    faktura = build_faktura(db_session, klient=klient)

    wynik = wysylka_email_dokumentow.wyslij_fakture_email(db_session, faktura.id, None)

    assert wynik.powodzenie is True
    assert len(wywolania) == 1
    assert wywolania[0]["do"] == "klient@przyklad.pl"
    assert len(wywolania[0]["zalaczniki"]) == 1
    assert len(wywolania[0]["zalaczniki"][0].tresc) > 0

    wpisy = historia_zmian_service.lista_historii(db_session, TypDokumentuHistorii.FAKTURA, faktura.id)
    wpis_email = next(w for w in wpisy if w.rodzaj_zdarzenia == RodzajZdarzeniaHistorii.WYSLANIE_EMAIL)
    assert "klient@przyklad.pl" in wpis_email.opis


def test_wyslij_oferte_email_sukces(db_session, seed_firma, monkeypatch):
    wywolania: list = []
    _monkeypatch_wysylka_sukces(monkeypatch, wywolania)
    klient = build_klient(db_session)
    klient.email = "oferta@przyklad.pl"
    db_session.commit()
    oferta = build_oferta(db_session, klient=klient)

    wynik = wysylka_email_dokumentow.wyslij_oferte_email(db_session, oferta.id, None)

    assert wynik.powodzenie is True
    assert wywolania[0]["do"] == "oferta@przyklad.pl"
    wpisy = historia_zmian_service.lista_historii(db_session, TypDokumentuHistorii.OFERTA, oferta.id)
    assert any(w.rodzaj_zdarzenia == RodzajZdarzeniaHistorii.WYSLANIE_EMAIL for w in wpisy)


def test_wyslij_dokument_magazynowy_email_sukces(db_session, seed_firma, monkeypatch):
    wywolania: list = []
    _monkeypatch_wysylka_sukces(monkeypatch, wywolania)
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)
    kontrahent = build_klient(db_session, nazwa="Odbiorca WZ")
    kontrahent.email = "wz@przyklad.pl"
    db_session.commit()

    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.WZ,
            data_dokumentu=DZIS,
            magazyn_zrodlowy_id=magazyn.id,
            kontrahent_id=kontrahent.id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("1"))],
        ),
    )

    wynik = wysylka_email_dokumentow.wyslij_dokument_magazynowy_email(db_session, dokument.id, None)

    assert wynik.powodzenie is True
    assert wywolania[0]["do"] == "wz@przyklad.pl"
    wpisy = historia_zmian_service.lista_historii(
        db_session, TypDokumentuHistorii.DOKUMENT_MAGAZYNOWY, dokument.id
    )
    assert any(w.rodzaj_zdarzenia == RodzajZdarzeniaHistorii.WYSLANIE_EMAIL for w in wpisy)


def test_wyslij_dokument_magazynowy_bez_kontrahenta_odrzucone(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)
    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.PW,
            data_dokumentu=DZIS,
            magazyn_docelowy_id=magazyn.id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("1"))],
        ),
    )

    with pytest.raises(HTTPException) as exc_info:
        wysylka_email_dokumentow.wyslij_dokument_magazynowy_email(db_session, dokument.id, None)
    assert exc_info.value.status_code == 400


def test_wyslij_zamowienie_email_sukces(db_session, seed_firma, monkeypatch):
    wywolania: list = []
    _monkeypatch_wysylka_sukces(monkeypatch, wywolania)
    dostawca = build_kontrahent(db_session)
    dostawca.email = "dostawca@przyklad.pl"
    db_session.commit()
    zamowienie = build_zamowienie_do_dostawcy(db_session, dostawca=dostawca)

    wynik = wysylka_email_dokumentow.wyslij_zamowienie_email(db_session, zamowienie.id, None)

    assert wynik.powodzenie is True
    assert wywolania[0]["do"] == "dostawca@przyklad.pl"
    wpisy = historia_zmian_service.lista_historii(
        db_session, TypDokumentuHistorii.ZAMOWIENIE_DO_DOSTAWCY, zamowienie.id
    )
    assert any(w.rodzaj_zdarzenia == RodzajZdarzeniaHistorii.WYSLANIE_EMAIL for w in wpisy)


def test_wyslij_email_brak_adresu_zwraca_niepowodzenie(db_session, seed_firma, monkeypatch):
    wywolania: list = []
    _monkeypatch_wysylka_sukces(monkeypatch, wywolania)
    klient = build_klient(db_session)
    assert klient.email is None
    faktura = build_faktura(db_session, klient=klient)

    wynik = wysylka_email_dokumentow.wyslij_fakture_email(db_session, faktura.id, None)

    assert wynik.powodzenie is False
    assert wywolania == []


def test_wyslij_email_adres_do_nadpisuje_domyslny_bez_zapisu(db_session, seed_firma, monkeypatch):
    """Nadpisany adres jest tylko na czas wysylki - Klient.email w bazie
    pozostaje niezmieniony."""
    wywolania: list = []
    _monkeypatch_wysylka_sukces(monkeypatch, wywolania)
    klient = build_klient(db_session)
    klient.email = "domyslny@przyklad.pl"
    db_session.commit()
    faktura = build_faktura(db_session, klient=klient)

    wynik = wysylka_email_dokumentow.wyslij_fakture_email(db_session, faktura.id, "inny@przyklad.pl")

    assert wynik.powodzenie is True
    assert wywolania[0]["do"] == "inny@przyklad.pl"
    db_session.refresh(klient)
    assert klient.email == "domyslny@przyklad.pl"


def test_wyslij_email_blad_smtp_zwraca_niepowodzenie_nie_wyjatek(db_session, seed_firma, monkeypatch):
    _monkeypatch_wysylka_blad(monkeypatch, "Serwer SMTP odrzucił dane logowania.")
    klient = build_klient(db_session)
    klient.email = "klient@przyklad.pl"
    db_session.commit()
    faktura = build_faktura(db_session, klient=klient)

    wynik = wysylka_email_dokumentow.wyslij_fakture_email(db_session, faktura.id, None)

    assert wynik.powodzenie is False
    assert "SMTP" in wynik.komunikat
    # Zaden wpis historii nie powstaje przy niepowodzeniu wysylki.
    wpisy = historia_zmian_service.lista_historii(db_session, TypDokumentuHistorii.FAKTURA, faktura.id)
    assert not any(w.rodzaj_zdarzenia == RodzajZdarzeniaHistorii.WYSLANIE_EMAIL for w in wpisy)


def test_renderuj_szablon_niestandardowy_placeholder_nie_rzuca():
    temat, tresc = renderuj(
        "Temat z {nieznany_placeholder}",
        "Treść z {tez_nieznany}",
        "Domyślny temat",
        "Domyślna treść",
        {"znany": "wartość"},
    )
    assert temat == "Temat z {nieznany_placeholder}"
    assert tresc == "Treść z {tez_nieznany}"


def test_renderuj_uzywa_domyslnego_gdy_szablon_pusty():
    temat, tresc = renderuj(None, None, "Domyślny temat {x}", "Domyślna treść {x}", {"x": "1"})
    assert temat == "Domyślny temat 1"
    assert tresc == "Domyślna treść 1"
