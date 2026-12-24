"""Migracja a4e1c9b7d230 na WLASNEJ bazie z istniejaca faktura: downgrade i
ponowny upgrade nie gubia danych, a stare wiersze dostaja NULL."""

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

import app.config as app_config
from app.database import Base
from app.models import Firma
from tests.conftest import REPO_ROOT, TEST_DATABASE_URL, migruj_baze
from tests.factories import build_faktura

URL = (
    make_url(TEST_DATABASE_URL)
    .set(database="faktury_pro_test_migracja_ksef")
    .render_as_string(hide_password=False)
)


def _cofnij(rewizja: str) -> None:
    oryginalny = app_config.DATABASE_URL
    app_config.DATABASE_URL = URL
    try:
        cfg = Config(str(REPO_ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
        command.downgrade(cfg, rewizja)
    finally:
        app_config.DATABASE_URL = oryginalny


def test_migracja_zachowuje_istniejace_faktury():
    migruj_baze(URL)
    silnik = create_engine(URL)
    try:
        with silnik.begin() as polaczenie:
            tabele = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
            polaczenie.execute(text(f"TRUNCATE {tabele} CASCADE"))
        with Session(silnik) as db:
            db.add(Firma(nazwa="Testowa Firma Sp. z o.o.", nip="1234563218"))
            db.commit()
            faktura = build_faktura(db)
            numer = faktura.numer
        silnik.dispose()

        _cofnij("efdcd77eecdb")
        with silnik.connect() as polaczenie:
            wiersz = polaczenie.execute(text("SELECT * FROM faktury")).mappings().one()
        assert "ksef_srodowisko" not in wiersz
        assert wiersz["numer"] == numer
        silnik.dispose()

        migruj_baze(URL)
        with silnik.connect() as polaczenie:
            wiersz = polaczenie.execute(text("SELECT * FROM faktury")).mappings().one()
        assert wiersz["numer"] == numer
        assert wiersz["ksef_srodowisko"] is None
    finally:
        silnik.dispose()
        migruj_baze(URL)
