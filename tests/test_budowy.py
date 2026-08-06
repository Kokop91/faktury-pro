"""Budowa (Faza 31) - podstawowe testy modelu/serwisu: tworzenie, filtrowanie,
dopasowanie prefiksowe (zamyka decyzje "tylko prefiks, nie substring"),
soft-delete, powiazanie z WZ/Oferta, i podsumowanie (suma WZ jako szacunek z
cen katalogowych, suma ofert jako prawdziwa wartosc)."""

from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models.enums import (
    StatusBudowy,
    TypDokumentuMagazynowego,
)
from app.schemas.budowa import BudowaCreate, BudowaUpdate
from app.schemas.magazyn import DokumentMagazynowyCreate, PozycjaDokumentuMagazynowegoCreate
from app.services import budowy as budowy_service
from app.services import magazyn_service
from tests.factories import build_budowa, build_magazyn, build_oferta, build_produkt

from datetime import date

DZIS = date(2026, 6, 15)


def test_utworz_budowe(db_session, seed_firma):
    budowa = budowy_service.utworz_budowe(db_session, BudowaCreate(nazwa="Osiedle Słoneczne"))

    assert budowa.id is not None
    assert budowa.nazwa == "Osiedle Słoneczne"
    assert budowa.status == StatusBudowy.AKTYWNA
    assert budowa.firma_id == seed_firma.id


def test_lista_budow_tylko_aktywne_filtruje(db_session, seed_firma):
    aktywna = build_budowa(db_session, nazwa="Aktywna budowa")
    zakonczona = build_budowa(db_session, nazwa="Zakonczona budowa")
    budowy_service.usun_budowe(db_session, zakonczona.id)

    wynik = budowy_service.lista_budow(db_session, 0, 50, tylko_aktywne=True)

    ids = {b.id for b in wynik}
    assert aktywna.id in ids
    assert zakonczona.id not in ids


def test_lista_budow_fraza_prefix_match_only(db_session, seed_firma):
    build_budowa(db_session, nazwa="Kwiatowa 5")

    dopasowane_prefiksem = budowy_service.lista_budow(db_session, 0, 50, tylko_aktywne=True, fraza="Kwiatowa")
    assert len(dopasowane_prefiksem) == 1

    # Fraza pasujaca tylko w SRODKU tekstu nie moze trafic - decyzja "tylko prefiks".
    dopasowane_substringiem = budowy_service.lista_budow(db_session, 0, 50, tylko_aktywne=True, fraza="wiatowa")
    assert dopasowane_substringiem == []


def test_usun_budowe_soft_delete(db_session, seed_firma):
    budowa = build_budowa(db_session)

    budowy_service.usun_budowe(db_session, budowa.id)

    odswiezona = budowy_service.pobierz_budowe(db_session, budowa.id)
    assert odswiezona.status == StatusBudowy.ZAKONCZONA


def test_aktualizuj_budowe(db_session, seed_firma):
    budowa = build_budowa(db_session, nazwa="Stara nazwa")

    zaktualizowana = budowy_service.aktualizuj_budowe(
        db_session, budowa.id, BudowaUpdate(nazwa="Nowa nazwa", adres="ul. Testowa 1")
    )

    assert zaktualizowana.nazwa == "Nowa nazwa"
    assert zaktualizowana.adres == "ul. Testowa 1"


def test_pobierz_budowe_404(db_session, seed_firma):
    with pytest.raises(HTTPException) as exc_info:
        budowy_service.pobierz_budowe(db_session, 999_999)
    assert exc_info.value.status_code == 404


def test_dokument_magazynowy_budowa_id_link(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)
    budowa = build_budowa(db_session)

    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.WZ,
            data_dokumentu=DZIS,
            magazyn_zrodlowy_id=magazyn.id,
            budowa_id=budowa.id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("1"))],
        ),
    )

    assert dokument.budowa_id == budowa.id
    assert dokument.budowa.nazwa == budowa.nazwa


def test_dokument_magazynowy_budowa_id_nieznana_404(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)

    with pytest.raises(HTTPException) as exc_info:
        magazyn_service.utworz_dokument_magazynowy(
            db_session,
            DokumentMagazynowyCreate(
                typ=TypDokumentuMagazynowego.WZ,
                data_dokumentu=DZIS,
                magazyn_zrodlowy_id=magazyn.id,
                budowa_id=999_999,
                pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("1"))],
            ),
        )
    assert exc_info.value.status_code == 404


def test_oferta_budowa_id_link(db_session, seed_firma):
    budowa = build_budowa(db_session)

    oferta = build_oferta(db_session, budowa_id=budowa.id)

    assert oferta.budowa_id == budowa.id
    assert oferta.budowa.nazwa == budowa.nazwa


def test_podsumowanie_budowy_sumuje_tylko_wz(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session, cena_netto_grosze=10_000)
    budowa = build_budowa(db_session)

    # PZ na tej samej budowie NIE powinno wliczac sie do sumy "wydanego towaru".
    magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.PZ,
            data_dokumentu=DZIS,
            magazyn_docelowy_id=magazyn.id,
            budowa_id=budowa.id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("10"))],
        ),
    )
    magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.WZ,
            data_dokumentu=DZIS,
            magazyn_zrodlowy_id=magazyn.id,
            budowa_id=budowa.id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt.id, ilosc=Decimal("3"))],
        ),
    )

    podsumowanie = budowy_service.podsumowanie_budowy(db_session, budowa.id)

    assert len(podsumowanie.dokumenty_magazynowe) == 2
    # 3 szt * 10 000 gr cena katalogowa = 30 000 gr - WYLACZNIE z WZ.
    assert podsumowanie.suma_wartosci_wydanego_towaru_grosze == 30_000


def test_podsumowanie_budowy_suma_ofert(db_session, seed_firma):
    budowa = build_budowa(db_session)
    oferta = build_oferta(db_session, budowa_id=budowa.id)

    podsumowanie = budowy_service.podsumowanie_budowy(db_session, budowa.id)

    assert len(podsumowanie.oferty) == 1
    assert podsumowanie.suma_ofert_grosze == oferta.suma_brutto_grosze


def test_dokument_magazynowy_out_serializuje_zagniezdzona_budowe_przez_http(client, seed_firma):
    """Sprawdza, ze DokumentMagazynowyOut/response_model faktycznie potrafi
    zserializowac relacje Budowa (Pydantic from_attributes na obiekcie ORM
    zaladowanym przez API, nie tylko na obiekcie z tej samej sesji testowej) -
    to jedyny test w tym pliku, ktory idzie przez prawdziwa warstwe HTTP."""
    magazyn = client.post("/magazyny", json={"nazwa": "Magazyn HTTP"}).json()
    produkt = client.post(
        "/produkty",
        json={
            "nazwa": "Produkt HTTP",
            "jednostka_miary": "szt",
            "cena_netto_grosze": 5000,
            "jest_magazynowy": True,
            "domyslna_stawka_vat": "23",
        },
    ).json()
    budowa = client.post("/budowy", json={"nazwa": "Budowa HTTP"}).json()

    odpowiedz = client.post(
        "/dokumenty-magazynowe",
        json={
            "typ": "wz",
            "data_dokumentu": str(DZIS),
            "magazyn_zrodlowy_id": magazyn["id"],
            "budowa_id": budowa["id"],
            "pozycje": [{"produkt_id": produkt["id"], "ilosc": "1"}],
        },
    )
    assert odpowiedz.status_code == 201, odpowiedz.text
    dokument = odpowiedz.json()["dokument"]
    assert dokument["budowa_id"] == budowa["id"]
    assert dokument["budowa"]["nazwa"] == "Budowa HTTP"
