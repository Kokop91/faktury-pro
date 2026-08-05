"""Inwentaryzacja: otwarcie robi migawke stanu, zamkniecie generuje korekty
PW/RW z roznic - a robi to WYLACZNIE przez magazyn_service.utworz_dokument_magazynowy
(ta sama, juz przetestowana logika zmiany stanow), wiec tu skupiamy sie na
logice specyficznej dla spisu: migawka, kolejnosc RW-przed-PW i atomowosc
zamkniecia."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models import StanMagazynowy
from app.models.enums import (
    StatusDokumentuMagazynowego,
    StatusInwentaryzacji,
    TrybBlokadyStanu,
    TypDokumentuMagazynowego,
)
from app.schemas.inwentaryzacja import AktualizacjaPozycjiInwentaryzacji, InwentaryzacjaCreate, WpisStanuFaktycznego
from app.schemas.magazyn import DokumentMagazynowyCreate, PozycjaDokumentuMagazynowegoCreate
from app.services import inwentaryzacja_service, magazyn_service
from tests.factories import build_magazyn, build_produkt

DZIS = date(2026, 6, 15)


def _stan(db, produkt_id: int, magazyn_id: int) -> Decimal:
    wiersz = db.execute(
        select(StanMagazynowy).where(
            StanMagazynowy.produkt_id == produkt_id, StanMagazynowy.magazyn_id == magazyn_id
        )
    ).scalar_one_or_none()
    return wiersz.ilosc if wiersz is not None else Decimal("0")


def _wprowadz_stan(db, magazyn_id: int, produkt_id: int, ilosc) -> None:
    magazyn_service.utworz_dokument_magazynowy(
        db,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.PZ,
            data_dokumentu=DZIS,
            magazyn_docelowy_id=magazyn_id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt_id, ilosc=Decimal(str(ilosc)))],
        ),
    )


def test_otworz_inwentaryzacje_snapshots_current_stan(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)
    usluga = build_produkt(db_session, jest_magazynowy=False)
    _wprowadz_stan(db_session, magazyn.id, produkt.id, 10)

    inwentaryzacja = inwentaryzacja_service.otworz_inwentaryzacje(
        db_session, InwentaryzacjaCreate(magazyn_id=magazyn.id)
    )

    pozycje_wg_produktu = {p.produkt_id: p for p in inwentaryzacja.pozycje}
    assert pozycje_wg_produktu[produkt.id].stan_systemowy == Decimal("10")
    assert pozycje_wg_produktu[produkt.id].stan_faktyczny is None
    assert usluga.id not in pozycje_wg_produktu


def test_otworz_inwentaryzacje_rejects_second_open_spis_same_magazyn(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    build_produkt(db_session)
    inwentaryzacja_service.otworz_inwentaryzacje(db_session, InwentaryzacjaCreate(magazyn_id=magazyn.id))

    with pytest.raises(HTTPException) as exc_info:
        inwentaryzacja_service.otworz_inwentaryzacje(db_session, InwentaryzacjaCreate(magazyn_id=magazyn.id))
    assert exc_info.value.status_code == 400


def test_zapisz_pozycje_rejects_unknown_produkt(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    build_produkt(db_session)
    usluga_poza_spisem = build_produkt(db_session, jest_magazynowy=False)
    inwentaryzacja = inwentaryzacja_service.otworz_inwentaryzacje(
        db_session, InwentaryzacjaCreate(magazyn_id=magazyn.id)
    )

    with pytest.raises(HTTPException) as exc_info:
        inwentaryzacja_service.zapisz_pozycje(
            db_session,
            inwentaryzacja.id,
            AktualizacjaPozycjiInwentaryzacji(
                pozycje=[WpisStanuFaktycznego(produkt_id=usluga_poza_spisem.id, stan_faktyczny=Decimal("1"))]
            ),
        )
    assert exc_info.value.status_code == 400


def test_zamknij_generates_rw_for_niedobor_and_pw_for_nadwyzka(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt_a = build_produkt(db_session, nazwa="Produkt A")
    produkt_b = build_produkt(db_session, nazwa="Produkt B")
    _wprowadz_stan(db_session, magazyn.id, produkt_a.id, 10)
    _wprowadz_stan(db_session, magazyn.id, produkt_b.id, 5)
    inwentaryzacja = inwentaryzacja_service.otworz_inwentaryzacje(
        db_session, InwentaryzacjaCreate(magazyn_id=magazyn.id)
    )
    inwentaryzacja_service.zapisz_pozycje(
        db_session,
        inwentaryzacja.id,
        AktualizacjaPozycjiInwentaryzacji(
            pozycje=[
                WpisStanuFaktycznego(produkt_id=produkt_a.id, stan_faktyczny=Decimal("6")),  # niedobor -4
                WpisStanuFaktycznego(produkt_id=produkt_b.id, stan_faktyczny=Decimal("8")),  # nadwyzka +3
            ]
        ),
    )

    zamknieta, dokumenty, ostrzezenia = inwentaryzacja_service.zamknij_inwentaryzacje(db_session, inwentaryzacja.id)

    assert zamknieta.status == StatusInwentaryzacji.ZAKONCZONA
    assert zamknieta.data_zakonczenia == date.today()
    assert ostrzezenia == []
    assert len(dokumenty) == 2
    rw = next(d for d in dokumenty if d.typ == TypDokumentuMagazynowego.RW)
    pw = next(d for d in dokumenty if d.typ == TypDokumentuMagazynowego.PW)
    assert rw.status == StatusDokumentuMagazynowego.ZATWIERDZONY
    assert pw.status == StatusDokumentuMagazynowego.ZATWIERDZONY
    assert {(p.produkt_id, p.ilosc) for p in rw.pozycje} == {(produkt_a.id, Decimal("4"))}
    assert {(p.produkt_id, p.ilosc) for p in pw.pozycje} == {(produkt_b.id, Decimal("3"))}
    assert _stan(db_session, produkt_a.id, magazyn.id) == Decimal("6")
    assert _stan(db_session, produkt_b.id, magazyn.id) == Decimal("8")


def test_zamknij_rw_failure_blocks_pw_atomically(db_session, seed_firma):
    """Jesli stan realnie zmienil sie MIEDZY otwarciem a zamknieciem spisu (tu:
    dodatkowa recznie wystawiona WZ), korekta RW wyliczona ze STAREJ migawki
    moze zejsc ponizej zera. W trybie blokuj cala operacja zamkniecia musi
    sie nie udac i NIE zostawic samej korekty PW (dla innego produktu w tym
    samym spisie) zapisanej samodzielnie."""
    seed_firma.tryb_blokady_ujemnego_stanu = TrybBlokadyStanu.BLOKUJ
    db_session.commit()
    magazyn = build_magazyn(db_session)
    produkt_a = build_produkt(db_session, nazwa="Produkt A")
    produkt_b = build_produkt(db_session, nazwa="Produkt B")
    _wprowadz_stan(db_session, magazyn.id, produkt_a.id, 2)
    _wprowadz_stan(db_session, magazyn.id, produkt_b.id, 5)
    inwentaryzacja = inwentaryzacja_service.otworz_inwentaryzacje(
        db_session, InwentaryzacjaCreate(magazyn_id=magazyn.id)
    )
    # Drift po otwarciu spisu: realny stan produktu A spada do 0, ale migawka
    # spisu wciaz mowi 2.
    magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.WZ,
            data_dokumentu=DZIS,
            magazyn_zrodlowy_id=magazyn.id,
            pozycje=[PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt_a.id, ilosc=Decimal("2"))],
        ),
    )
    inwentaryzacja_service.zapisz_pozycje(
        db_session,
        inwentaryzacja.id,
        AktualizacjaPozycjiInwentaryzacji(
            pozycje=[
                # roznica wg migawki: 0 - 2 = -2 -> RW ilosc 2, ale realny stan
                # to juz 0, wiec RW zejdzie na -2.
                WpisStanuFaktycznego(produkt_id=produkt_a.id, stan_faktyczny=Decimal("0")),
                WpisStanuFaktycznego(produkt_id=produkt_b.id, stan_faktyczny=Decimal("8")),
            ]
        ),
    )

    with pytest.raises(HTTPException):
        inwentaryzacja_service.zamknij_inwentaryzacje(db_session, inwentaryzacja.id)
    db_session.rollback()

    assert _stan(db_session, produkt_b.id, magazyn.id) == Decimal("5")
    nadal_otwarta = inwentaryzacja_service.pobierz_inwentaryzacje(db_session, inwentaryzacja.id)
    assert nadal_otwarta.status == StatusInwentaryzacji.W_TRAKCIE
    dokumenty_pw = magazyn_service.lista_dokumentow_magazynowych(
        db_session, 0, 100, TypDokumentuMagazynowego.PW, None, None, None
    )
    assert dokumenty_pw == []


def test_zamknij_already_closed_spis_rejected(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    build_produkt(db_session)
    inwentaryzacja = inwentaryzacja_service.otworz_inwentaryzacje(
        db_session, InwentaryzacjaCreate(magazyn_id=magazyn.id)
    )
    inwentaryzacja_service.zamknij_inwentaryzacje(db_session, inwentaryzacja.id)

    with pytest.raises(HTTPException) as exc_info:
        inwentaryzacja_service.zamknij_inwentaryzacje(db_session, inwentaryzacja.id)
    assert exc_info.value.status_code == 400


def test_zamknij_skips_items_without_stan_faktyczny(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt_policzony = build_produkt(db_session, nazwa="Policzony")
    produkt_niepoliczony = build_produkt(db_session, nazwa="Niepoliczony")
    _wprowadz_stan(db_session, magazyn.id, produkt_policzony.id, 10)
    _wprowadz_stan(db_session, magazyn.id, produkt_niepoliczony.id, 5)
    inwentaryzacja = inwentaryzacja_service.otworz_inwentaryzacje(
        db_session, InwentaryzacjaCreate(magazyn_id=magazyn.id)
    )
    inwentaryzacja_service.zapisz_pozycje(
        db_session,
        inwentaryzacja.id,
        AktualizacjaPozycjiInwentaryzacji(
            pozycje=[WpisStanuFaktycznego(produkt_id=produkt_policzony.id, stan_faktyczny=Decimal("9"))]
        ),
    )

    zamknieta, dokumenty, _ = inwentaryzacja_service.zamknij_inwentaryzacje(db_session, inwentaryzacja.id)

    assert zamknieta.status == StatusInwentaryzacji.ZAKONCZONA
    assert len(dokumenty) == 1
    assert dokumenty[0].typ == TypDokumentuMagazynowego.RW
    # Niepoliczony produkt zostaje niezmieniony - spis go pominal.
    assert _stan(db_session, produkt_niepoliczony.id, magazyn.id) == Decimal("5")
