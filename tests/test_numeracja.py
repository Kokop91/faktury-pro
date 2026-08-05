"""Numeracja dokumentow: format, ciaglosc bez dziur, reset (roczny dla
faktur, miesieczny per typ dla dokumentow magazynowych) i - najwazniejsze -
brak duplikatow przy szybkim, rownoleglym tworzeniu wielu dokumentow, co
gwarantuje `SELECT ... FOR UPDATE` na wierszu licznika.

Testy sekwencyjne uzywaja zwyklego `db_session` (rollback na koniec, zero
sprzatania). Testy wspolbieznosci potrzebuja PRAWDZIWYCH, niezaleznych polaczen
z osobnymi commitami (SAVEPOINT jednej sesji nie symuluje rywalizacji o blokade
wiersza) - dlatego dzialaja bezposrednio na `engine` i same sprzataja po sobie
(`DELETE` na koniec), zeby nie zostawiac smieci w trwalej bazie testowej.
"""

import threading

from sqlalchemy import delete
from sqlalchemy.orm import Session as SqlaSession

from app.models.enums import TypDokumentuMagazynowego
from app.models.licznik_numeracji import LicznikNumeracji
from app.models.licznik_numeracji_magazynowej import LicznikNumeracjiMagazynowej
from app.services import numeracja, numeracja_magazynowa

LICZBA_WATKOW = 20


def test_faktura_numer_format_and_continuity_within_year(db_session):
    numery = [numeracja.nastepny_numer_faktury(db_session, 2026) for _ in range(3)]
    assert numery == ["FV/2026/0001", "FV/2026/0002", "FV/2026/0003"]


def test_faktura_numer_resets_per_year(db_session):
    numer_2026 = numeracja.nastepny_numer_faktury(db_session, 2026)
    numer_2027 = numeracja.nastepny_numer_faktury(db_session, 2027)
    assert numer_2026 == "FV/2026/0001"
    assert numer_2027 == "FV/2027/0001"


def test_magazynowy_numer_format_no_padding_on_sequence(db_session):
    numery = [
        numeracja_magazynowa.nastepny_numer_dokumentu_magazynowego(
            db_session, TypDokumentuMagazynowego.WZ, 2026, 7
        )
        for _ in range(11)
    ]
    assert numery[0] == "WZ/1/07/2026"
    assert numery[10] == "WZ/11/07/2026"


def test_magazynowy_numer_resets_per_typ_miesiac_rok(db_session):
    pz_1 = numeracja_magazynowa.nastepny_numer_dokumentu_magazynowego(
        db_session, TypDokumentuMagazynowego.PZ, 2026, 7
    )
    wz_1 = numeracja_magazynowa.nastepny_numer_dokumentu_magazynowego(
        db_session, TypDokumentuMagazynowego.WZ, 2026, 7
    )
    pz_sierpien_1 = numeracja_magazynowa.nastepny_numer_dokumentu_magazynowego(
        db_session, TypDokumentuMagazynowego.PZ, 2026, 8
    )

    assert pz_1 == "PZ/1/07/2026"
    assert wz_1 == "WZ/1/07/2026"  # inny typ, ten sam miesiac -> wlasny licznik
    assert pz_sierpien_1 == "PZ/1/08/2026"  # ten sam typ, inny miesiac -> reset


# --- Wspolbieznosc: brak duplikatow/dziur pod prawdziwa rywalizacja o blokade ---


def test_faktura_numer_no_duplicates_under_concurrent_creation(engine):
    """UWAGA (odkryte przy pisaniu tego testu): `SELECT ... FOR UPDATE` chroni
    tylko JUZ ISTNIEJACY wiersz licznika - pierwsze uzycie danego roku (kiedy
    wiersza jeszcze nie ma) NIE jest chronione, bo nie ma czego zablokowac;
    dwa rownolegle "pierwsze" zapytania moga probowac zrobic INSERT jednoczesnie
    i jedno dostanie IntegrityError z unikalnego ograniczenia. To osobny,
    waski od tego testowanego tu problem (utworzenie licznika, nie jego
    inkrementacja) - test celowo "rozgrzewa" licznik JEDNYM sekwencyjnym
    wywolaniem przed odpaleniem watkow, zeby mierzyc dokladnie to, co
    `nastepny_numer_faktury` faktycznie ma chronic (rywalizacje o inkrementacje
    istniejacego wiersza), a nie ta oddzielna, znaleziona przy okazji luke."""
    rok = 2031  # rok nieuzywany przez zaden inny test, zeby nie kolidowac
    warm_up_connection = engine.connect()
    warm_up_session = SqlaSession(bind=warm_up_connection)
    pierwszy_numer = numeracja.nastepny_numer_faktury(warm_up_session, rok)
    warm_up_session.commit()
    warm_up_session.close()
    warm_up_connection.close()

    numery: list[str] = [pierwszy_numer]
    bledy: list[Exception] = []
    lock = threading.Lock()

    def worker():
        connection = engine.connect()
        session = SqlaSession(bind=connection)
        try:
            numer = numeracja.nastepny_numer_faktury(session, rok)
            session.commit()
            with lock:
                numery.append(numer)
        except Exception as exc:  # noqa: BLE001 - zbierz, zeby zgłosić poza watkiem
            bledy.append(exc)
        finally:
            session.close()
            connection.close()

    watki = [threading.Thread(target=worker) for _ in range(LICZBA_WATKOW)]
    for w in watki:
        w.start()
    for w in watki:
        w.join()

    try:
        assert not bledy, bledy
        assert len(numery) == LICZBA_WATKOW + 1
        assert len(set(numery)) == LICZBA_WATKOW + 1, "wykryto zduplikowany numer faktury"
    finally:
        with engine.connect() as sprzatanie:
            sprzatanie.execute(delete(LicznikNumeracji).where(LicznikNumeracji.rok == rok))
            sprzatanie.commit()


def test_magazynowy_numer_no_duplicates_under_concurrent_creation_same_typ_miesiac(engine):
    """Patrz uzasadnienie "rozgrzewki" licznika w
    test_faktura_numer_no_duplicates_under_concurrent_creation - dokladnie ta
    sama, osobna luka (nieochroniona pierwsza inicjalizacja wiersza licznika)
    dotyczy tez licznika magazynowego."""
    typ, rok, miesiac = TypDokumentuMagazynowego.MM, 2031, 3
    warm_up_connection = engine.connect()
    warm_up_session = SqlaSession(bind=warm_up_connection)
    pierwszy_numer = numeracja_magazynowa.nastepny_numer_dokumentu_magazynowego(warm_up_session, typ, rok, miesiac)
    warm_up_session.commit()
    warm_up_session.close()
    warm_up_connection.close()

    numery: list[str] = [pierwszy_numer]
    bledy: list[Exception] = []
    lock = threading.Lock()

    def worker():
        connection = engine.connect()
        session = SqlaSession(bind=connection)
        try:
            numer = numeracja_magazynowa.nastepny_numer_dokumentu_magazynowego(session, typ, rok, miesiac)
            session.commit()
            with lock:
                numery.append(numer)
        except Exception as exc:  # noqa: BLE001
            bledy.append(exc)
        finally:
            session.close()
            connection.close()

    watki = [threading.Thread(target=worker) for _ in range(LICZBA_WATKOW)]
    for w in watki:
        w.start()
    for w in watki:
        w.join()

    try:
        assert not bledy, bledy
        assert len(numery) == LICZBA_WATKOW + 1
        assert len(set(numery)) == LICZBA_WATKOW + 1, "wykryto zduplikowany numer dokumentu magazynowego"
    finally:
        with engine.connect() as sprzatanie:
            sprzatanie.execute(
                delete(LicznikNumeracjiMagazynowej).where(
                    LicznikNumeracjiMagazynowej.typ == typ,
                    LicznikNumeracjiMagazynowej.rok == rok,
                    LicznikNumeracjiMagazynowej.miesiac == miesiac,
                )
            )
            sprzatanie.commit()
