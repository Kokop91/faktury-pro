"""Najwyzszy priorytet: czy zapisanie dokumentu magazynowego faktycznie
aktualizuje StanMagazynowy o wlasciwa wartosc, we wlasciwym kierunku, dla
kazdego typu dokumentu - to dokladnie ta sciezka, ktorej awaria ominela
wszystkie dotychczasowe reczne przeglady regresyjne (patrz CLAUDE.md/plan
tej sesji)."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models import StanMagazynowy
from app.models.enums import StatusDokumentuMagazynowego, TrybBlokadyStanu, TypDokumentuMagazynowego
from app.schemas.magazyn import (
    DokumentMagazynowyCreate,
    DokumentMagazynowyUpdate,
    PozycjaDokumentuMagazynowegoCreate,
)
from app.services import magazyn_service
from tests.factories import build_magazyn, build_produkt

DZIS = date(2026, 6, 15)


def _stan(db, produkt_id: int, magazyn_id: int) -> Decimal:
    wiersz = db.execute(
        select(StanMagazynowy).where(
            StanMagazynowy.produkt_id == produkt_id, StanMagazynowy.magazyn_id == magazyn_id
        )
    ).scalar_one_or_none()
    return wiersz.ilosc if wiersz is not None else Decimal("0")


def _dokument(typ, *, zrodlowy=None, docelowy=None, pozycje, **kwargs) -> DokumentMagazynowyCreate:
    return DokumentMagazynowyCreate(
        typ=typ,
        data_dokumentu=DZIS,
        magazyn_zrodlowy_id=zrodlowy,
        magazyn_docelowy_id=docelowy,
        pozycje=pozycje,
        **kwargs,
    )


def _pozycja(produkt_id: int, ilosc) -> PozycjaDokumentuMagazynowegoCreate:
    return PozycjaDokumentuMagazynowegoCreate(produkt_id=produkt_id, ilosc=Decimal(str(ilosc)))


# --- Podstawowy kierunek zmiany stanu per typ dokumentu ---


def test_pz_increases_stan_magazynowy_docelowy(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)

    dokument, ostrzezenia = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(TypDokumentuMagazynowego.PZ, docelowy=magazyn.id, pozycje=[_pozycja(produkt.id, 10)]),
    )

    assert ostrzezenia == []
    assert _stan(db_session, produkt.id, magazyn.id) == Decimal("10")


def test_wz_decreases_stan_magazynowy_zrodlowy(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)
    magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(TypDokumentuMagazynowego.PZ, docelowy=magazyn.id, pozycje=[_pozycja(produkt.id, 10)]),
    )

    magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(TypDokumentuMagazynowego.WZ, zrodlowy=magazyn.id, pozycje=[_pozycja(produkt.id, 4)]),
    )

    assert _stan(db_session, produkt.id, magazyn.id) == Decimal("6")


def test_pw_increases_docelowy(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)

    magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(TypDokumentuMagazynowego.PW, docelowy=magazyn.id, pozycje=[_pozycja(produkt.id, 3)]),
    )

    assert _stan(db_session, produkt.id, magazyn.id) == Decimal("3")


def test_rw_decreases_zrodlowy(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)
    magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(TypDokumentuMagazynowego.PW, docelowy=magazyn.id, pozycje=[_pozycja(produkt.id, 10)]),
    )

    magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(TypDokumentuMagazynowego.RW, zrodlowy=magazyn.id, pozycje=[_pozycja(produkt.id, 6)]),
    )

    assert _stan(db_session, produkt.id, magazyn.id) == Decimal("4")


def test_mm_moves_between_two_magazyny_atomically(db_session, seed_firma):
    magazyn_a = build_magazyn(db_session, nazwa="Magazyn A")
    magazyn_b = build_magazyn(db_session, nazwa="Magazyn B")
    produkt = build_produkt(db_session)
    magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(TypDokumentuMagazynowego.PZ, docelowy=magazyn_a.id, pozycje=[_pozycja(produkt.id, 10)]),
    )

    magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(
            TypDokumentuMagazynowego.MM,
            zrodlowy=magazyn_a.id,
            docelowy=magazyn_b.id,
            pozycje=[_pozycja(produkt.id, 7)],
        ),
    )

    assert _stan(db_session, produkt.id, magazyn_a.id) == Decimal("3")
    assert _stan(db_session, produkt.id, magazyn_b.id) == Decimal("7")


def test_mm_same_source_and_destination_rejected(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)

    with pytest.raises(HTTPException) as exc_info:
        magazyn_service.utworz_dokument_magazynowy(
            db_session,
            _dokument(
                TypDokumentuMagazynowego.MM,
                zrodlowy=magazyn.id,
                docelowy=magazyn.id,
                pozycje=[_pozycja(produkt.id, 1)],
            ),
        )
    assert exc_info.value.status_code == 400


def test_document_rejects_usluga_produkt(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    usluga = build_produkt(db_session, jest_magazynowy=False)

    with pytest.raises(HTTPException) as exc_info:
        magazyn_service.utworz_dokument_magazynowy(
            db_session,
            _dokument(TypDokumentuMagazynowego.PZ, docelowy=magazyn.id, pozycje=[_pozycja(usluga.id, 1)]),
        )
    assert exc_info.value.status_code == 400


def test_pz_rejects_magazyn_zrodlowy_provided(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)

    with pytest.raises(HTTPException) as exc_info:
        magazyn_service.utworz_dokument_magazynowy(
            db_session,
            _dokument(
                TypDokumentuMagazynowego.PZ,
                zrodlowy=magazyn.id,
                docelowy=magazyn.id,
                pozycje=[_pozycja(produkt.id, 1)],
            ),
        )
    assert exc_info.value.status_code == 400


def test_wz_requires_magazyn_zrodlowy(db_session, seed_firma):
    produkt = build_produkt(db_session)

    with pytest.raises(HTTPException) as exc_info:
        magazyn_service.utworz_dokument_magazynowy(
            db_session,
            _dokument(TypDokumentuMagazynowego.WZ, pozycje=[_pozycja(produkt.id, 1)]),
        )
    assert exc_info.value.status_code == 400


# --- Ujemny stan: tryb ostrzegaj/blokuj ---


def test_negative_stock_blokuj_mode_raises_400(db_session, seed_firma):
    seed_firma.tryb_blokady_ujemnego_stanu = TrybBlokadyStanu.BLOKUJ
    db_session.commit()
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)

    with pytest.raises(HTTPException) as exc_info:
        magazyn_service.utworz_dokument_magazynowy(
            db_session,
            _dokument(TypDokumentuMagazynowego.WZ, zrodlowy=magazyn.id, pozycje=[_pozycja(produkt.id, 5)]),
        )
    assert exc_info.value.status_code == 400


def test_negative_stock_ostrzegaj_mode_returns_warning_and_commits(db_session, seed_firma):
    assert seed_firma.tryb_blokady_ujemnego_stanu == TrybBlokadyStanu.OSTRZEGAJ
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)

    dokument, ostrzezenia = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(TypDokumentuMagazynowego.WZ, zrodlowy=magazyn.id, pozycje=[_pozycja(produkt.id, 5)]),
    )

    assert len(ostrzezenia) == 1
    assert _stan(db_session, produkt.id, magazyn.id) == Decimal("-5")
    # Dokument mimo ostrzezenia zostal faktycznie zapisany (nie tylko zwalidowany).
    zapisany = magazyn_service.pobierz_dokument_magazynowy(db_session, dokument.id)
    assert zapisany.id == dokument.id


def test_partial_failure_rolls_back_all_positions_atomically(db_session, seed_firma):
    """Dwie pozycje w jednym dokumencie WZ, w trybie BLOKUJ: pierwsza pozycja
    sama w sobie nie zeszlaby ponizej zera, druga owszem. Caly dokument to
    jedna transakcja - blad na drugiej pozycji musi cofnac tez juz naliczona
    zmiane z pierwszej, nie tylko odrzucic druga."""
    seed_firma.tryb_blokady_ujemnego_stanu = TrybBlokadyStanu.BLOKUJ
    db_session.commit()
    magazyn = build_magazyn(db_session)
    produkt_ok = build_produkt(db_session, nazwa="Produkt z zapasem")
    produkt_zejdzie_na_minus = build_produkt(db_session, nazwa="Produkt bez zapasu")
    magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(
            TypDokumentuMagazynowego.PZ,
            docelowy=magazyn.id,
            pozycje=[_pozycja(produkt_ok.id, 10), _pozycja(produkt_zejdzie_na_minus.id, 2)],
        ),
    )

    with pytest.raises(HTTPException):
        magazyn_service.utworz_dokument_magazynowy(
            db_session,
            _dokument(
                TypDokumentuMagazynowego.WZ,
                zrodlowy=magazyn.id,
                pozycje=[_pozycja(produkt_ok.id, 5), _pozycja(produkt_zejdzie_na_minus.id, 5)],
            ),
        )
    # Mirror tego, co w produkcji robi app.database.get_db (db.close() cofa
    # niezacommitowana transakcje) - service warstwa sama nie robi rollbacku.
    db_session.rollback()

    assert _stan(db_session, produkt_ok.id, magazyn.id) == Decimal("10")
    assert _stan(db_session, produkt_zejdzie_na_minus.id, magazyn.id) == Decimal("2")


# --- commit=False: wywolujacy kontroluje moment zapisu ---


def test_commit_false_leaves_decision_to_caller(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)

    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(TypDokumentuMagazynowego.PZ, docelowy=magazyn.id, pozycje=[_pozycja(produkt.id, 8)]),
        commit=False,
    )
    # Widoczne w tej samej, jeszcze niezacommitowanej transakcji (flush()).
    assert _stan(db_session, produkt.id, magazyn.id) == Decimal("8")

    db_session.rollback()

    assert _stan(db_session, produkt.id, magazyn.id) == Decimal("0")
    with pytest.raises(HTTPException) as exc_info:
        magazyn_service.pobierz_dokument_magazynowy(db_session, dokument.id)
    assert exc_info.value.status_code == 404


# --- Edycja dokumentu roboczego: przeliczenie stanu ---


def test_aktualizuj_dokument_recomputes_stan_same_product_quantity_change(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)
    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(TypDokumentuMagazynowego.PZ, docelowy=magazyn.id, pozycje=[_pozycja(produkt.id, 10)]),
    )
    assert _stan(db_session, produkt.id, magazyn.id) == Decimal("10")

    magazyn_service.aktualizuj_dokument_magazynowy(
        db_session,
        dokument.id,
        DokumentMagazynowyUpdate(pozycje=[_pozycja(produkt.id, 15)]),
    )

    # Nie 10+15=25 (podwojne naliczenie) - stara wartosc jest cofnieta PRZED
    # naliczeniem nowej.
    assert _stan(db_session, produkt.id, magazyn.id) == Decimal("15")


def test_aktualizuj_dokument_recomputes_stan_different_product(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt_a = build_produkt(db_session, nazwa="Produkt A")
    produkt_b = build_produkt(db_session, nazwa="Produkt B")
    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(TypDokumentuMagazynowego.PZ, docelowy=magazyn.id, pozycje=[_pozycja(produkt_a.id, 10)]),
    )

    magazyn_service.aktualizuj_dokument_magazynowy(
        db_session,
        dokument.id,
        DokumentMagazynowyUpdate(pozycje=[_pozycja(produkt_b.id, 7)]),
    )

    assert _stan(db_session, produkt_a.id, magazyn.id) == Decimal("0")
    assert _stan(db_session, produkt_b.id, magazyn.id) == Decimal("7")


def test_aktualizuj_dokument_rejects_when_status_zatwierdzony(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)
    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(TypDokumentuMagazynowego.PZ, docelowy=magazyn.id, pozycje=[_pozycja(produkt.id, 10)]),
    )
    magazyn_service.zatwierdz_dokument_magazynowy(db_session, dokument.id)

    with pytest.raises(HTTPException) as exc_info:
        magazyn_service.aktualizuj_dokument_magazynowy(
            db_session,
            dokument.id,
            DokumentMagazynowyUpdate(pozycje=[_pozycja(produkt.id, 20)]),
        )
    assert exc_info.value.status_code == 400


def test_zatwierdz_dokument_is_one_way_only(db_session, seed_firma):
    magazyn = build_magazyn(db_session)
    produkt = build_produkt(db_session)
    dokument, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        _dokument(TypDokumentuMagazynowego.PZ, docelowy=magazyn.id, pozycje=[_pozycja(produkt.id, 10)]),
    )
    assert dokument.status == StatusDokumentuMagazynowego.ROBOCZY

    zatwierdzony = magazyn_service.zatwierdz_dokument_magazynowy(db_session, dokument.id)
    assert zatwierdzony.status == StatusDokumentuMagazynowego.ZATWIERDZONY

    with pytest.raises(HTTPException) as exc_info:
        magazyn_service.zatwierdz_dokument_magazynowy(db_session, dokument.id)
    assert exc_info.value.status_code == 400
