"""Bootstrap testowej bazy danych.

KRYTYCZNE: `app.config.DATABASE_URL` i `app.database.engine`/`SessionLocal` sa
zamrozone przy PIERWSZYM imporcie tych modulow (patrz CLAUDE.md). Dlatego ten
plik ustawia `os.environ["DATABASE_URL"]` na dedykowana baze testowa jako
pierwsze wykonywalne instrukcje, przed jakimkolwiek importem `app.*`/
`alembic.*` - gdziekolwiek indziej w repozytorium.
"""

import os
import sys
from pathlib import Path

# Python z Microsoft Store w venv potrafi nie znalezc init.tcl/tk.tcl - wskazujemy
# biblioteki Tcl/Tk interpretera bazowego, zeby testy GUI dzialaly, a nie byly pomijane.
for _zmienna, _katalog in (("TCL_LIBRARY", "tcl8.6"), ("TK_LIBRARY", "tk8.6")):
    _sciezka = Path(sys.base_prefix) / "tcl" / _katalog
    if _sciezka.is_dir():
        os.environ[_zmienna] = str(_sciezka)

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

load_dotenv()
_dev_url = os.environ.get(
    "DATABASE_URL", "postgresql://postgres:haslo123@localhost:5432/faktury_pro"
)
TEST_DATABASE_URL = (
    make_url(_dev_url).set(database="faktury_pro_test").render_as_string(hide_password=False)
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

# --- Od tego miejsca wolno importowac app.*/alembic.* ---


import psycopg2  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session as SqlaSession  # noqa: E402

import app.config as app_config  # noqa: E402
import app.models  # noqa: E402,F401 - rejestruje modele w Base.metadata
from app.database import get_db  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402
from app.models import Firma  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def _adres_administracyjny(url: str) -> str:
    return make_url(url).set(database="postgres").render_as_string(hide_password=False)


def _utworz_baze_jesli_brak(url: str) -> None:
    nazwa_bazy = make_url(url).database
    polaczenie = psycopg2.connect(_adres_administracyjny(url))
    polaczenie.autocommit = True
    try:
        with polaczenie.cursor() as kursor:
            kursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", (nazwa_bazy,))
            if kursor.fetchone() is None:
                kursor.execute(f'CREATE DATABASE "{nazwa_bazy}"')
    finally:
        polaczenie.close()


def migruj_baze(url: str) -> None:
    """Tworzy baze (jesli brak) i uruchamia PRAWDZIWE migracje Alembic wzgledem
    niej - nie `Base.metadata.create_all`, zeby testy faktycznie przechodzily
    przez ten sam lancuch migracji co produkcja.

    `alembic/env.py` samo odczytuje `app.config.DATABASE_URL` przy KAZDYM
    wywolaniu (Alembic re-wykonuje env.py za kazdym razem), wiec tymczasowa
    podmiana tego atrybutu modulu (nie `os.environ`, ktory appka czyta tylko
    raz przy pierwszym imporcie) pozwala zmigrowac DOWOLNA baze - uzywane tez
    przez testy izolacji profili/backupu do zmigrowania dodatkowych baz."""
    _utworz_baze_jesli_brak(url)
    oryginalny = app_config.DATABASE_URL
    app_config.DATABASE_URL = url
    try:
        cfg = Config(str(REPO_ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
        command.upgrade(cfg, "head")
    finally:
        app_config.DATABASE_URL = oryginalny


@pytest.fixture(scope="session")
def engine():
    migruj_baze(TEST_DATABASE_URL)
    eng = create_engine(TEST_DATABASE_URL)
    yield eng
    eng.dispose()


@pytest.fixture
def db_session(engine):
    """Kazdy test dostaje niezalezna sesje opakowana w SAVEPOINT - funkcje
    serwisowe robia `db.commit()` wewnatrz siebie (potwierdzone w calym
    app/services/*.py), wiec goly `session.rollback()` na koniec testu NIE
    dawalby izolacji (patrz notatka pamieci projektu).

    `join_transaction_mode="create_savepoint"` (SQLAlchemy >=2.0.30, wbudowane
    wsparcie dla dokladnie tego scenariusza testowego) sprawia, ze WSZYSTKIE
    commit()/rollback() wywolywane przez kod serwisowy wewnatrz tej sesji
    operuja WYLACZNIE na wewnetrznym SAVEPOINCIE (automatycznie odnawianym po
    kazdym z nich) i nigdy nie dotykaja prawdziwej transakcji na surowym
    polaczeniu - zweryfikowane bezposrednim testem, bo starszy, recznie
    pisany wzorzec "nasluchuj after_transaction_end i odnow SAVEPOINT" NIE
    dawal poprawnej izolacji dla rollback() (kaskadowo cofal cala transakcje,
    nie tylko biezacy SAVEPOINT). Koncowy `outer_trans.rollback()` kasuje
    WSZYSTKO niezaleznie od tego, ile razy serwis zdazyl juz "zacommitowac"."""
    connection = engine.connect()
    outer_trans = connection.begin()
    session = SqlaSession(bind=connection, join_transaction_mode="create_savepoint")

    try:
        yield session
    finally:
        session.close()
        outer_trans.rollback()
        connection.close()


@pytest.fixture
def seed_firma(db_session) -> Firma:
    """Wiekszosc modulu magazynowego/finansowego wymaga DOKLADNIE jednego
    wiersza Firma (patrz _pobierz_jedyna_firme w kilku serwisach)."""
    firma = Firma(nazwa="Testowa Firma Sp. z o.o.", nip="1234563218")
    db_session.add(firma)
    db_session.commit()
    db_session.refresh(firma)
    return firma


@pytest.fixture
def client(db_session):
    """TestClient FastAPI z podmienionym `get_db`, zeby routery widzialy
    dokladnie ta sama, SAVEPOINT-owana sesje co reszta testu (jedna spojna
    transakcja, rollback na koniec)."""

    def _get_db_override():
        yield db_session

    fastapi_app.dependency_overrides[get_db] = _get_db_override
    try:
        with TestClient(fastapi_app) as test_client:
            yield test_client
    finally:
        fastapi_app.dependency_overrides.pop(get_db, None)
