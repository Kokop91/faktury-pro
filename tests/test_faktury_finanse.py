"""Przeliczenia finansowe: zaokraglenie netto/VAT/brutto per pozycja i per
stawka (integer grosze, ROUND_HALF_UP), sugestia MPP, przejscia statusu
faktury i platnosci - blad w ktorejkolwiek z tych funkcji oznacza bezposrednio
zle kwoty na prawdziwym dokumencie ksiegowym."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models import WeryfikacjaBialejListy
from app.models.enums import StatusFaktury, StawkaVat, TypDokumentu, TypKontrahenta
from app.schemas.faktura import FakturaCreate, PlatnoscCreate, PozycjaFakturyCreate
from app.services import faktury as faktury_service
from app.services import mpp_service, platnosci as platnosci_service
from tests.factories import build_klient, build_produkt

DZIS = date(2026, 6, 15)


def _pozycja(nazwa="Pozycja", ilosc="1", cena_netto_grosze=10_000, stawka=StawkaVat.STAWKA_23):
    return PozycjaFakturyCreate(
        nazwa=nazwa,
        ilosc=Decimal(str(ilosc)),
        jednostka_miary="szt",
        cena_netto_grosze=cena_netto_grosze,
        stawka_vat=stawka,
    )


def _faktura_in(klient_id, pozycje, **kwargs):
    kwargs.setdefault("typ_dokumentu", TypDokumentu.FAKTURA_VAT)
    kwargs.setdefault("data_wystawienia", DZIS)
    kwargs.setdefault("data_sprzedazy", DZIS)
    return FakturaCreate(klient_id=klient_id, pozycje=pozycje, **kwargs)


def _wystaw_fakture(db, klient_id, pozycje, **kwargs):
    faktura = faktury_service.utworz_fakture(db, _faktura_in(klient_id, pozycje, **kwargs))
    return faktury_service.zmien_status_faktury(db, faktura.id, StatusFaktury.WYSTAWIONA)


# --- Zaokraglenie per pozycja ---


def test_rounding_half_up_boundary_netto(db_session, seed_firma):
    klient = build_klient(db_session)
    # 1 grosz * 0.5 sztuki = 0.5 grosza -> ROUND_HALF_UP -> 1, nie 0.
    faktura = faktury_service.utworz_fakture(
        db_session, _faktura_in(klient.id, [_pozycja(ilosc="0.5", cena_netto_grosze=1)])
    )
    assert faktura.pozycje[0].wartosc_netto_grosze == 1


@pytest.mark.parametrize(
    "netto_grosze,stawka,oczekiwany_vat",
    [
        (50, StawkaVat.STAWKA_23, 12),  # 50 * 0.23 = 11.5 -> 12
        (150, StawkaVat.STAWKA_5, 8),  # 150 * 0.05 = 7.5 -> 8
        (50, StawkaVat.STAWKA_5, 3),  # 50 * 0.05 = 2.5 -> 3
    ],
)
def test_rounding_half_up_boundary_vat(db_session, seed_firma, netto_grosze, stawka, oczekiwany_vat):
    klient = build_klient(db_session)
    faktura = faktury_service.utworz_fakture(
        db_session, _faktura_in(klient.id, [_pozycja(ilosc="1", cena_netto_grosze=netto_grosze, stawka=stawka)])
    )
    pozycja = faktura.pozycje[0]
    assert pozycja.wartosc_netto_grosze == netto_grosze
    assert pozycja.wartosc_vat_grosze == oczekiwany_vat
    assert pozycja.wartosc_brutto_grosze == netto_grosze + oczekiwany_vat


@pytest.mark.parametrize(
    "stawka,udzial",
    [
        (StawkaVat.STAWKA_23, Decimal("0.23")),
        (StawkaVat.STAWKA_8, Decimal("0.08")),
        (StawkaVat.STAWKA_5, Decimal("0.05")),
        (StawkaVat.STAWKA_0, Decimal("0")),
        (StawkaVat.ZW, Decimal("0")),
    ],
)
def test_kazda_stawka_vat_liczona_poprawnie(db_session, seed_firma, stawka, udzial):
    klient = build_klient(db_session)
    faktura = faktury_service.utworz_fakture(
        db_session,
        _faktura_in(klient.id, [_pozycja(ilosc="3", cena_netto_grosze=1234, stawka=stawka)]),
    )
    pozycja = faktura.pozycje[0]
    oczekiwany_netto = 1234 * 3
    oczekiwany_vat = int((Decimal(oczekiwany_netto) * udzial).quantize(Decimal("1")))
    assert pozycja.wartosc_netto_grosze == oczekiwany_netto
    assert pozycja.wartosc_vat_grosze == oczekiwany_vat
    assert pozycja.wartosc_brutto_grosze == oczekiwany_netto + oczekiwany_vat


def test_podsumowanie_wg_stawek_sums_correctly(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = faktury_service.utworz_fakture(
        db_session,
        _faktura_in(
            klient.id,
            [
                _pozycja("A", ilosc="2", cena_netto_grosze=1000, stawka=StawkaVat.STAWKA_23),
                _pozycja("B", ilosc="1", cena_netto_grosze=500, stawka=StawkaVat.STAWKA_23),
                _pozycja("C", ilosc="1", cena_netto_grosze=300, stawka=StawkaVat.STAWKA_8),
            ],
        ),
    )

    podsumowanie = faktury_service.podsumowanie_wg_stawek(faktura.pozycje)
    wg_stawki = {w["stawka_vat"]: w for w in podsumowanie}

    assert wg_stawki[StawkaVat.STAWKA_23]["netto_grosze"] == 2500
    assert wg_stawki[StawkaVat.STAWKA_23]["vat_grosze"] == 575  # 2500 * 0.23
    assert wg_stawki[StawkaVat.STAWKA_8]["netto_grosze"] == 300
    assert wg_stawki[StawkaVat.STAWKA_8]["vat_grosze"] == 24  # 300 * 0.08


def test_precyzja_duzych_kwot_wielu_pozycji_bez_utraty_grosza(db_session, seed_firma):
    klient = build_klient(db_session)
    pozycje = [
        _pozycja(f"Pozycja {i}", ilosc="1", cena_netto_grosze=999_999_999, stawka=StawkaVat.STAWKA_23)
        for i in range(20)
    ]
    faktura = faktury_service.utworz_fakture(db_session, _faktura_in(klient.id, pozycje))

    oczekiwany_netto = 999_999_999 * 20
    oczekiwany_vat = sum(
        int((Decimal(999_999_999) * Decimal("0.23")).quantize(Decimal("1"))) for _ in range(20)
    )
    assert faktura.suma_netto_grosze == oczekiwany_netto
    assert faktura.suma_vat_grosze == oczekiwany_vat
    assert faktura.suma_brutto_grosze == oczekiwany_netto + oczekiwany_vat


# --- MPP (split payment) ---


def test_mpp_suggested_above_threshold_with_zalacznik15_and_nip(db_session, seed_firma):
    klient = build_klient(db_session, nip="5252399825")
    build_produkt(db_session, nazwa="Wyrob stalowy", objety_zalacznikiem_15=True)
    faktura = faktury_service.utworz_fakture(
        db_session,
        _faktura_in(
            klient.id,
            [_pozycja("Wyrob stalowy", ilosc="1", cena_netto_grosze=2_000_000, stawka=StawkaVat.STAWKA_23)],
        ),
    )
    assert faktura.suma_brutto_grosze >= mpp_service.PROG_MPP_GROSZE
    assert faktura.wymaga_mpp is True


def test_mpp_not_suggested_below_threshold(db_session, seed_firma):
    klient = build_klient(db_session, nip="5252399825")
    build_produkt(db_session, nazwa="Wyrob stalowy", objety_zalacznikiem_15=True)
    faktura = faktury_service.utworz_fakture(
        db_session,
        _faktura_in(klient.id, [_pozycja("Wyrob stalowy", ilosc="1", cena_netto_grosze=1000)]),
    )
    assert faktura.wymaga_mpp is False


def test_mpp_not_suggested_without_nip_b2c(db_session, seed_firma):
    klient = build_klient(db_session, nip=None)
    build_produkt(db_session, nazwa="Wyrob stalowy", objety_zalacznikiem_15=True)
    faktura = faktury_service.utworz_fakture(
        db_session,
        _faktura_in(
            klient.id,
            [_pozycja("Wyrob stalowy", ilosc="1", cena_netto_grosze=2_000_000, stawka=StawkaVat.STAWKA_23)],
        ),
    )
    assert faktura.wymaga_mpp is False


def test_mpp_not_suggested_without_zalacznik15_pozycja(db_session, seed_firma):
    klient = build_klient(db_session, nip="5252399825")
    faktura = faktury_service.utworz_fakture(
        db_session,
        _faktura_in(
            klient.id,
            [_pozycja("Zwykla usluga", ilosc="1", cena_netto_grosze=2_000_000, stawka=StawkaVat.STAWKA_23)],
        ),
    )
    assert faktura.wymaga_mpp is False


@pytest.mark.parametrize("status_vat", ["Zwolniony", "Niezarejestrowany"])
def test_mpp_not_suggested_when_biala_lista_wyklucza(db_session, seed_firma, status_vat):
    klient = build_klient(db_session, nip="5252399825")
    build_produkt(db_session, nazwa="Wyrob stalowy", objety_zalacznikiem_15=True)
    db_session.add(
        WeryfikacjaBialejListy(
            klient_id=klient.id,
            nip=klient.nip,
            data_na_dzien=DZIS,
            znaleziono=True,
            status_vat=status_vat,
        )
    )
    db_session.commit()

    faktura = faktury_service.utworz_fakture(
        db_session,
        _faktura_in(
            klient.id,
            [_pozycja("Wyrob stalowy", ilosc="1", cena_netto_grosze=2_000_000, stawka=StawkaVat.STAWKA_23)],
        ),
    )
    assert faktura.wymaga_mpp is False


def test_mpp_manual_override_wins_over_suggestion(db_session, seed_firma):
    klient = build_klient(db_session, nip="5252399825")
    build_produkt(db_session, nazwa="Wyrob stalowy", objety_zalacznikiem_15=True)

    # Powyzej progu + zalacznik 15 -> sugestia byla by True, ale reczne False wygrywa.
    faktura_nadpisana = faktury_service.utworz_fakture(
        db_session,
        _faktura_in(
            klient.id,
            [_pozycja("Wyrob stalowy", ilosc="1", cena_netto_grosze=2_000_000, stawka=StawkaVat.STAWKA_23)],
            wymaga_mpp=False,
        ),
    )
    assert faktura_nadpisana.wymaga_mpp is False

    # Ponizej progu -> sugestia bylaby False, ale reczne True wygrywa (dobrowolne MPP).
    faktura_wymuszona = faktury_service.utworz_fakture(
        db_session, _faktura_in(klient.id, [_pozycja(cena_netto_grosze=1000)], wymaga_mpp=True)
    )
    assert faktura_wymuszona.wymaga_mpp is True


# --- Przejscia statusu faktury ---


def test_status_transition_robocza_do_wystawiona_dozwolone(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = faktury_service.utworz_fakture(db_session, _faktura_in(klient.id, [_pozycja()]))
    zaktualizowana = faktury_service.zmien_status_faktury(db_session, faktura.id, StatusFaktury.WYSTAWIONA)
    assert zaktualizowana.status == StatusFaktury.WYSTAWIONA


def test_status_transition_robocza_do_oplacona_bezposrednio_niedozwolone(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = faktury_service.utworz_fakture(db_session, _faktura_in(klient.id, [_pozycja()]))
    with pytest.raises(HTTPException) as exc_info:
        faktury_service.zmien_status_faktury(db_session, faktura.id, StatusFaktury.OPLACONA)
    assert exc_info.value.status_code == 400


def test_status_transition_z_terminalnego_oplacona_niedozwolone(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = _wystaw_fakture(db_session, klient.id, [_pozycja(cena_netto_grosze=100)])
    platnosci_service.dodaj_platnosc(
        db_session, faktura.id, PlatnoscCreate(data_platnosci=DZIS, kwota_grosze=faktura.suma_brutto_grosze)
    )
    faktura_oplacona = faktury_service.pobierz_fakture(db_session, faktura.id)
    assert faktura_oplacona.status == StatusFaktury.OPLACONA

    with pytest.raises(HTTPException) as exc_info:
        faktury_service.zmien_status_faktury(db_session, faktura.id, StatusFaktury.WYSTAWIONA)
    assert exc_info.value.status_code == 400


# --- Platnosci ---


def test_dodaj_platnosc_partial_sets_oplacona_czesciowo(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = _wystaw_fakture(db_session, klient.id, [_pozycja(ilosc="1", cena_netto_grosze=10_000)])
    polowa = faktura.suma_brutto_grosze // 2

    platnosci_service.dodaj_platnosc(db_session, faktura.id, PlatnoscCreate(data_platnosci=DZIS, kwota_grosze=polowa))

    odswiezona = faktury_service.pobierz_fakture(db_session, faktura.id)
    assert odswiezona.status == StatusFaktury.OPLACONA_CZESCIOWO
    assert odswiezona.kwota_pozostala_grosze == faktura.suma_brutto_grosze - polowa


def test_dodaj_platnosc_full_sets_oplacona(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = _wystaw_fakture(db_session, klient.id, [_pozycja(cena_netto_grosze=10_000)])

    platnosci_service.dodaj_platnosc(
        db_session, faktura.id, PlatnoscCreate(data_platnosci=DZIS, kwota_grosze=faktura.suma_brutto_grosze)
    )

    odswiezona = faktury_service.pobierz_fakture(db_session, faktura.id)
    assert odswiezona.status == StatusFaktury.OPLACONA
    assert odswiezona.kwota_pozostala_grosze == 0


def test_dodaj_platnosc_overpayment_rejected(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = _wystaw_fakture(db_session, klient.id, [_pozycja(cena_netto_grosze=10_000)])

    with pytest.raises(HTTPException) as exc_info:
        platnosci_service.dodaj_platnosc(
            db_session,
            faktura.id,
            PlatnoscCreate(data_platnosci=DZIS, kwota_grosze=faktura.suma_brutto_grosze + 1),
        )
    assert exc_info.value.status_code == 400


def test_dodaj_platnosc_blocked_for_robocza(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = faktury_service.utworz_fakture(db_session, _faktura_in(klient.id, [_pozycja(cena_netto_grosze=10_000)]))

    with pytest.raises(HTTPException) as exc_info:
        platnosci_service.dodaj_platnosc(db_session, faktura.id, PlatnoscCreate(data_platnosci=DZIS, kwota_grosze=100))
    assert exc_info.value.status_code == 400


def test_dodaj_platnosc_blocked_for_anulowana(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = faktury_service.utworz_fakture(db_session, _faktura_in(klient.id, [_pozycja(cena_netto_grosze=10_000)]))
    faktury_service.zmien_status_faktury(db_session, faktura.id, StatusFaktury.ANULOWANA)

    with pytest.raises(HTTPException) as exc_info:
        platnosci_service.dodaj_platnosc(db_session, faktura.id, PlatnoscCreate(data_platnosci=DZIS, kwota_grosze=100))
    assert exc_info.value.status_code == 400


def test_oblicz_status_efektywny_po_terminie_nie_jest_trwale_zapisywany(db_session, seed_firma):
    klient = build_klient(db_session)
    faktura = _wystaw_fakture(
        db_session,
        klient.id,
        [_pozycja(cena_netto_grosze=10_000)],
        termin_platnosci=DZIS - timedelta(days=5),
    )
    assert faktura.status == StatusFaktury.WYSTAWIONA

    efektywny = platnosci_service.oblicz_status_efektywny(faktura, DZIS)
    assert efektywny == StatusFaktury.PO_TERMINIE

    # Sam odczyt (bez platnosci) nie zapisuje "po terminie" trwale w bazie.
    odswiezona = faktury_service.pobierz_fakture(db_session, faktura.id)
    assert odswiezona.status == StatusFaktury.WYSTAWIONA
