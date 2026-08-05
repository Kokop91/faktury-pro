"""Izolacja profili firm (Faza 25): dane biznesowe zyja w calkowicie
oddzielnych bazach danych, haslo appki zyje w oddzielnym katalogu per profil,
a mechanizm laczacy oba (`FAKTURY_PRO_PROFIL_BAZA` -> `app.config.DATABASE_URL`)
dziala tak, jak zaklada CLAUDE.md."""

import subprocess
import sys

import psycopg2
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session as SqlaSession

from app.models import Klient, Magazyn, Produkt
from tests.conftest import REPO_ROOT, TEST_DATABASE_URL, _adres_administracyjny, migruj_baze
from tests.factories import build_klient, build_magazyn, build_produkt


def _url_dla(nazwa_bazy: str) -> str:
    return make_url(TEST_DATABASE_URL).set(database=nazwa_bazy).render_as_string(hide_password=False)


@pytest.fixture
def zbuduj_baze_profilu():
    """Tworzy i migruje niezalezna baze danych "profilu" na zadanie, usuwa ja
    po tescie - kazdy profil dostaje wlasna, prawdziwie oddzielna baze
    (mirror mechanizmu z app/profil.py: `faktury_pro_<id_profilu>`)."""
    silniki: list = []
    nazwy: list[str] = []

    def _zbuduj(nazwa_bazy: str):
        url = _url_dla(nazwa_bazy)
        migruj_baze(url)
        silnik = create_engine(url)
        silniki.append(silnik)
        nazwy.append(nazwa_bazy)
        return silnik

    yield _zbuduj

    for silnik in silniki:
        silnik.dispose()
    polaczenie = psycopg2.connect(_adres_administracyjny(TEST_DATABASE_URL))
    polaczenie.autocommit = True
    try:
        with polaczenie.cursor() as kursor:
            for nazwa in nazwy:
                kursor.execute(f'DROP DATABASE IF EXISTS "{nazwa}" WITH (FORCE)')
    finally:
        polaczenie.close()


def test_dane_utworzone_w_profilu_a_sa_niewidoczne_w_profilu_b(zbuduj_baze_profilu):
    from app.models import Firma

    silnik_a = zbuduj_baze_profilu("faktury_pro_test_profil_a")
    silnik_b = zbuduj_baze_profilu("faktury_pro_test_profil_b")

    sesja_a = SqlaSession(bind=silnik_a)
    firma_a = Firma(nazwa="Firma A", nip="1111111111")
    sesja_a.add(firma_a)
    sesja_a.commit()
    build_klient(sesja_a, nazwa="Klient tylko w A")
    build_produkt(sesja_a, nazwa="Produkt tylko w A")
    build_magazyn(sesja_a, nazwa="Magazyn tylko w A")
    sesja_a.close()

    sesja_b = SqlaSession(bind=silnik_b)
    firma_b = Firma(nazwa="Firma B", nip="2222222222")
    sesja_b.add(firma_b)
    sesja_b.commit()

    assert sesja_b.execute(select(Klient)).scalars().all() == []
    assert sesja_b.execute(select(Produkt)).scalars().all() == []
    assert sesja_b.execute(select(Magazyn)).scalars().all() == []
    sesja_b.close()


def test_haslo_profilu_a_nie_dziala_w_profilu_b(tmp_path, monkeypatch):
    import gui.auth as auth

    katalog_a = tmp_path / "profil_a"
    katalog_b = tmp_path / "profil_b"

    monkeypatch.setenv("LOCALAPPDATA", str(katalog_a))
    auth.ustaw_haslo("sekret-firmy-a")
    assert auth.zweryfikuj_haslo("sekret-firmy-a") is True

    monkeypatch.setenv("LOCALAPPDATA", str(katalog_b))
    assert auth.czy_haslo_ustawione() is False
    assert auth.zweryfikuj_haslo("sekret-firmy-a") is False

    auth.ustaw_haslo("sekret-firmy-b")
    assert auth.zweryfikuj_haslo("sekret-firmy-b") is True
    assert auth.zweryfikuj_haslo("sekret-firmy-a") is False

    monkeypatch.setenv("LOCALAPPDATA", str(katalog_a))
    assert auth.zweryfikuj_haslo("sekret-firmy-a") is True
    assert auth.zweryfikuj_haslo("sekret-firmy-b") is False


def _resolved_database_url(tmp_path, nazwa_bazy: str) -> str:
    """Uruchamia SWIEZY proces Pythona (app.config zamraza DATABASE_URL przy
    pierwszym imporcie, wiec w OBECNYM procesie testowym nie da sie tego
    bezpiecznie sprawdzic) z ustawiona `FAKTURY_PRO_PROFIL_BAZA` i BEZ
    `DATABASE_URL`/dostepu do `.env` repozytorium (`cwd` w katalogu
    tymczasowym, bez pliku `.env` - symulacja trybu produktowego u
    uzytkownika koncowego, gdzie appka NIE ma `.env`)."""
    env = {
        "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", ""),
        "PATH": __import__("os").environ.get("PATH", ""),
        "PYTHONPATH": str(REPO_ROOT),
        "FAKTURY_PRO_PROFIL_BAZA": nazwa_bazy,
    }
    wynik = subprocess.run(
        [sys.executable, "-c", "import app.config as c; print(c.DATABASE_URL)"],
        capture_output=True,
        text=True,
        cwd=str(tmp_path),
        env=env,
        check=True,
    )
    return wynik.stdout.strip()


def test_profil_baza_env_var_resolves_distinct_database_url(tmp_path):
    katalog_a = tmp_path / "a"
    katalog_b = tmp_path / "b"
    katalog_a.mkdir()
    katalog_b.mkdir()

    url_a = _resolved_database_url(katalog_a, "faktury_pro_x_profil_a")
    url_b = _resolved_database_url(katalog_b, "faktury_pro_x_profil_b")

    assert url_a != url_b
    assert "faktury_pro_x_profil_a" in url_a
    assert "faktury_pro_x_profil_b" in url_b
