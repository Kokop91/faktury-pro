"""Kopia zapasowa i przywracanie (gui/kopia_zapasowa.py): pelny cykl backup ->
modyfikacja -> restore musi odtworzyc DOKLADNIE stan z momentu backupu, a
zle haslo nigdy nie moze uszkodzic biezacych danych.

Ten plik dziala na WLASNEJ, calkowicie izolowanej bazie (`faktury_pro_test_backup`)
- `przywroc_z_backupu` robi prawdziwe `DROP DATABASE`/`engine.dispose()`, co
byloby niszczace dla bazy wspoldzielonej z reszta zestawu testow (patrz plan
tej sesji). `app.config.DATABASE_URL` i `app.database.engine`/`SessionLocal`
sa podmieniane na czas kazdego testu (funkcje w kopia_zapasowa.py czytaja je
w czasie wywolania, nie raz przy imporcie), a `LOCALAPPDATA` na katalog
tymczasowy (logo/ustawienia profilu)."""

import psycopg2
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session as SqlaSession
from sqlalchemy.orm import sessionmaker

import app.config as app_config
import app.database as app_database
import gui.kopia_zapasowa as kopia_zapasowa
from app.models import Firma, Klient
from tests.conftest import TEST_DATABASE_URL, _adres_administracyjny, migruj_baze

BACKUP_DB_URL = (
    make_url(TEST_DATABASE_URL).set(database="faktury_pro_test_backup").render_as_string(hide_password=False)
)
HASLO = "haslo-testowej-kopii-zapasowej-2026"


@pytest.fixture
def backup_env(tmp_path, monkeypatch):
    polaczenie = psycopg2.connect(_adres_administracyjny(TEST_DATABASE_URL))
    polaczenie.autocommit = True
    try:
        with polaczenie.cursor() as kursor:
            kursor.execute('DROP DATABASE IF EXISTS "faktury_pro_test_backup" WITH (FORCE)')
    finally:
        polaczenie.close()
    migruj_baze(BACKUP_DB_URL)

    silnik = create_engine(BACKUP_DB_URL)
    sesja_fabryka = sessionmaker(bind=silnik)

    monkeypatch.setattr(app_config, "DATABASE_URL", BACKUP_DB_URL)
    monkeypatch.setattr(app_database, "engine", silnik)
    monkeypatch.setattr(app_database, "SessionLocal", sesja_fabryka)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))

    yield sesja_fabryka

    silnik.dispose()


def _seeduj_firme_i_klienta(sesja_fabryka, nazwa_firmy="Firma Testowa Backup", nazwa_klienta="Klient poczatkowy"):
    sesja = sesja_fabryka()
    firma = Firma(nazwa=nazwa_firmy, nip="1234563218")
    sesja.add(firma)
    sesja.commit()
    klient = Klient(firma_id=firma.id, nazwa=nazwa_klienta)
    sesja.add(klient)
    sesja.commit()
    sesja.close()


def _nazwy_klientow(sesja_fabryka) -> set[str]:
    sesja = sesja_fabryka()
    try:
        return {k.nazwa for k in sesja.execute(select(Klient)).scalars().all()}
    finally:
        sesja.close()


def test_backup_then_restore_round_trip_preserves_data(backup_env, tmp_path):
    _seeduj_firme_i_klienta(backup_env, nazwa_klienta="Klient sprzed backupu")

    plik_kopii = kopia_zapasowa.wykonaj_backup(tmp_path / "kopie", HASLO)
    assert plik_kopii.exists()
    assert plik_kopii.stat().st_size > 0

    # Modyfikacja PO backupie - restore musi ja cofnac.
    sesja = backup_env()
    sesja.add(Klient(firma_id=sesja.execute(select(Firma)).scalars().first().id, nazwa="Klient dodany po backupie"))
    sesja.commit()
    sesja.close()
    assert _nazwy_klientow(backup_env) == {"Klient sprzed backupu", "Klient dodany po backupie"}

    kopia_zapasowa.przywroc_z_backupu(plik_kopii, HASLO)

    assert _nazwy_klientow(backup_env) == {"Klient sprzed backupu"}


def test_restore_wrong_password_raises_and_does_not_touch_current_data(backup_env, tmp_path):
    _seeduj_firme_i_klienta(backup_env, nazwa_klienta="Klient sprzed backupu")
    plik_kopii = kopia_zapasowa.wykonaj_backup(tmp_path / "kopie", HASLO)

    sesja = backup_env()
    sesja.add(Klient(firma_id=sesja.execute(select(Firma)).scalars().first().id, nazwa="Klient dodany po backupie"))
    sesja.commit()
    sesja.close()

    with pytest.raises(kopia_zapasowa.NieprawidloweHaslo):
        kopia_zapasowa.przywroc_z_backupu(plik_kopii, "zupelnie-inne-haslo")

    # Zle haslo nie zmienilo (ani nie uszkodzilo) biezacych danych - deszyfrowanie
    # zawodzi ZANIM cokolwiek dotknie bazy (patrz kolejnosc w przywroc_z_backupu).
    assert _nazwy_klientow(backup_env) == {"Klient sprzed backupu", "Klient dodany po backupie"}


def test_restore_corrupted_magic_raises_blad_kopii(tmp_path):
    plik = tmp_path / "uszkodzony.fpbk"
    plik.write_bytes(b"XXXX" + bytes([1]) + b"\x00" * 16 + b"smieci")

    with pytest.raises(kopia_zapasowa.BladKopiiZapasowej):
        kopia_zapasowa.podejrzyj_manifest(plik, HASLO)


def test_restore_unsupported_wersja_raises_blad_kopii(tmp_path):
    plik = tmp_path / "zla_wersja.fpbk"
    plik.write_bytes(kopia_zapasowa.MAGIC + bytes([99]) + b"\x00" * 16 + b"smieci")

    with pytest.raises(kopia_zapasowa.BladKopiiZapasowej):
        kopia_zapasowa.podejrzyj_manifest(plik, HASLO)


def test_podejrzyj_manifest_zwraca_dane_bez_dotykania_serwera(backup_env, tmp_path, monkeypatch):
    _seeduj_firme_i_klienta(backup_env, nazwa_firmy="Firma Do Podejrzenia")
    plik_kopii = kopia_zapasowa.wykonaj_backup(tmp_path / "kopie", HASLO)

    def _nie_wolno_wolac():
        raise AssertionError("podejrzyj_manifest nie powinien zatrzymywac serwera FastAPI")

    monkeypatch.setattr("gui.proces_aplikacji.zatrzymaj_serwer_fastapi", _nie_wolno_wolac)

    manifest = kopia_zapasowa.podejrzyj_manifest(plik_kopii, HASLO)

    assert manifest["nazwa_firmy"] == "Firma Do Podejrzenia"
    assert manifest["wersja_formatu"] == kopia_zapasowa.WERSJA_FORMATU
