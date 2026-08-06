"""Weryfikacja migracji c2235dcc7918 (Faza 31) - PIERWSZEJ w tym repo, ktora
realnie przeksztalca dane istniejacych wierszy. Dziala na WLASNEJ, calkowicie
izolowanej bazie (mirror tests/test_backup_restore.py) - migrowanej NAJPIERW
do rewizji SPRZED tej migracji, recznie zasilonej surowym SQL symulujacym
prawdziwe, sprzed-tej-fazy dane z wolnym tekstem w kolumnie 'budowa', a
DOPIERO POTEM zmigrowanej do head - dokladnie tak, jak przebiegnie to na
prawdziwej instalacji uzytkownika."""

import psycopg2
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

import app.config as app_config
from tests.conftest import REPO_ROOT, TEST_DATABASE_URL, _adres_administracyjny

MIGRACJA_DB_URL = (
    make_url(TEST_DATABASE_URL)
    .set(database="faktury_pro_test_migracja_budowa")
    .render_as_string(hide_password=False)
)
REWIZJA_PRZED_BUDOWA = "53a78df9c0fb"


def _polacz_admin():
    polaczenie = psycopg2.connect(_adres_administracyjny(MIGRACJA_DB_URL))
    polaczenie.autocommit = True
    return polaczenie


def _cfg() -> Config:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    return cfg


def _migruj(rewizja: str, w_dol: bool = False) -> None:
    """`alembic/env.py` czyta `app.config.DATABASE_URL` (modulowy atrybut, na
    nowo przy KAZDYM wywolaniu Alembica), nie `Config.sqlalchemy.url` - mirror
    `tests/conftest.py:migruj_baze`, tylko z mozliwoscia podania DOWOLNEJ
    docelowej rewizji (nie tylko "head"), potrzebnej tutaj do zatrzymania sie
    TUZ PRZED migracja Budowy."""
    oryginalny = app_config.DATABASE_URL
    app_config.DATABASE_URL = MIGRACJA_DB_URL
    try:
        cfg = _cfg()
        if w_dol:
            command.downgrade(cfg, rewizja)
        else:
            command.upgrade(cfg, rewizja)
    finally:
        app_config.DATABASE_URL = oryginalny


@pytest.fixture
def baza_przed_migracja():
    admin = _polacz_admin()
    try:
        with admin.cursor() as kursor:
            kursor.execute(
                'DROP DATABASE IF EXISTS "faktury_pro_test_migracja_budowa" WITH (FORCE)'
            )
            kursor.execute('CREATE DATABASE "faktury_pro_test_migracja_budowa"')
    finally:
        admin.close()

    _migruj(REWIZJA_PRZED_BUDOWA)

    polaczenie = psycopg2.connect(MIGRACJA_DB_URL)
    polaczenie.autocommit = True
    try:
        yield polaczenie
    finally:
        polaczenie.close()


def _zasiej_dane_sprzed_migracji(polaczenie) -> dict:
    """Wstawia surowym SQL dane w KSZTALCIE sprzed Fazy 31 (kolumna 'budowa'
    to wolny tekst) - w tym: dwa dokumenty z DOKLADNIE ta sama nazwa budowy
    ale rozna bialymi znakami (maja sie polaczyc w JEDEN wiersz budowy, zgodnie
    z decyzja o normalizacji trim), jeden z pusta/None budowa (ma zostac
    pominiety), i jedna oferta z osobna budowa."""
    with polaczenie.cursor() as kursor:
        kursor.execute(
            "INSERT INTO firmy "
            "(nazwa, nip, kraj, typ_podatnika, domyslna_stawka_vat, "
            "tryb_blokady_ujemnego_stanu, przypomnienia_w_dniu_terminu) "
            "VALUES (%s, %s, 'Polska', 'OSOBA_NIEFIZYCZNA', 'STAWKA_23', 'OSTRZEGAJ', false) RETURNING id",
            ("Testowa Firma", "1234563218"),
        )
        firma_id = kursor.fetchone()[0]

        kursor.execute(
            "INSERT INTO klienci (firma_id, nazwa, kraj, domyslna_waluta, "
            "domyslny_termin_platnosci_dni, aktywny, typ_kontrahenta) "
            "VALUES (%s, 'Klient Testowy', 'Polska', 'PLN', 14, true, 'KLIENT') RETURNING id",
            (firma_id,),
        )
        klient_id = kursor.fetchone()[0]

        # Dwa dokumenty z ta sama budowa, rozna bialymi znakami - maja sie
        # zdedupikowac do JEDNEGO wiersza budowy (decyzja: trim, bez case-fold).
        kursor.execute(
            "INSERT INTO dokumenty_magazynowe (typ, status, numer, data_dokumentu, budowa) "
            "VALUES ('WZ', 'ZATWIERDZONY', 'WZ/1/06/2026', '2026-06-15', 'Osiedle Słoneczne') RETURNING id"
        )
        dokument_a_id = kursor.fetchone()[0]
        kursor.execute(
            "INSERT INTO dokumenty_magazynowe (typ, status, numer, data_dokumentu, budowa) "
            "VALUES ('WZ', 'ZATWIERDZONY', 'WZ/2/06/2026', '2026-06-16', '  Osiedle Słoneczne  ') RETURNING id"
        )
        dokument_b_id = kursor.fetchone()[0]
        # Dokument bez budowy (NULL) - musi przetrwac migracje z budowa_id=NULL.
        kursor.execute(
            "INSERT INTO dokumenty_magazynowe (typ, status, numer, data_dokumentu, budowa) "
            "VALUES ('PZ', 'ZATWIERDZONY', 'PZ/1/06/2026', '2026-06-17', NULL) RETURNING id"
        )
        dokument_c_id = kursor.fetchone()[0]

        kursor.execute(
            "INSERT INTO oferty (numer, klient_id, data_wystawienia, data_waznosci, "
            "waluta, kurs_waluty, status, budowa) "
            "VALUES ('OF/1/06/2026', %s, '2026-06-15', '2026-07-15', 'PLN', 1, 'ROBOCZA', 'Osiedle Słoneczne') "
            "RETURNING id",
            (klient_id,),
        )
        oferta_id = kursor.fetchone()[0]

    return {
        "firma_id": firma_id,
        "klient_id": klient_id,
        "dokument_a_id": dokument_a_id,
        "dokument_b_id": dokument_b_id,
        "dokument_c_id": dokument_c_id,
        "oferta_id": oferta_id,
    }


def test_migracja_backfilluje_i_deduplikuje_po_trim(baza_przed_migracja):
    ids = _zasiej_dane_sprzed_migracji(baza_przed_migracja)

    _migruj("head")

    with baza_przed_migracja.cursor() as kursor:
        kursor.execute("SELECT id, nazwa FROM budowy")
        budowy = kursor.fetchall()
        # Dokladnie JEDNA budowa: dwa warianty tekstowe z dokumentow
        # ("Osiedle Słoneczne" / "  Osiedle Słoneczne  ") ORAZ budowa oferty
        # zdedukowaly sie do jednego wiersza po trim().
        assert len(budowy) == 1
        budowa_id, nazwa = budowy[0]
        assert nazwa == "Osiedle Słoneczne"

        kursor.execute(
            "SELECT budowa_id FROM dokumenty_magazynowe WHERE id = %s", (ids["dokument_a_id"],)
        )
        assert kursor.fetchone()[0] == budowa_id
        kursor.execute(
            "SELECT budowa_id FROM dokumenty_magazynowe WHERE id = %s", (ids["dokument_b_id"],)
        )
        assert kursor.fetchone()[0] == budowa_id
        kursor.execute(
            "SELECT budowa_id FROM dokumenty_magazynowe WHERE id = %s", (ids["dokument_c_id"],)
        )
        assert kursor.fetchone()[0] is None

        kursor.execute("SELECT budowa_id FROM oferty WHERE id = %s", (ids["oferta_id"],))
        assert kursor.fetchone()[0] == budowa_id

        # Kolumna tekstowa 'budowa' fizycznie znikla z obu tabel.
        kursor.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'dokumenty_magazynowe' AND column_name = 'budowa'"
        )
        assert kursor.fetchone() is None
        kursor.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'oferty' AND column_name = 'budowa'"
        )
        assert kursor.fetchone() is None


def test_migracja_downgrade_odtwarza_tekst(baza_przed_migracja):
    ids = _zasiej_dane_sprzed_migracji(baza_przed_migracja)

    _migruj("head")
    _migruj(REWIZJA_PRZED_BUDOWA, w_dol=True)

    with baza_przed_migracja.cursor() as kursor:
        kursor.execute(
            "SELECT budowa FROM dokumenty_magazynowe WHERE id = %s", (ids["dokument_a_id"],)
        )
        assert kursor.fetchone()[0] == "Osiedle Słoneczne"
        kursor.execute(
            "SELECT budowa FROM dokumenty_magazynowe WHERE id = %s", (ids["dokument_c_id"],)
        )
        assert kursor.fetchone()[0] is None
        kursor.execute("SELECT budowa FROM oferty WHERE id = %s", (ids["oferta_id"],))
        assert kursor.fetchone()[0] == "Osiedle Słoneczne"

        kursor.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'dokumenty_magazynowe' AND column_name = 'budowa_id'"
        )
        assert kursor.fetchone() is None
        kursor.execute(
            "SELECT to_regclass('budowy')"
        )
        assert kursor.fetchone()[0] is None
