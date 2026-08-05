"""Haslo appki (gui/auth.py) - jedyna bariera dostepu do lokalnych danych
firmy (appka jednostanowiskowa, endpointy FastAPI bez wlasnej autoryzacji,
patrz CLAUDE.md sekcja Auth)."""

import json

import pytest

import gui.auth as auth


@pytest.fixture(autouse=True)
def _izolowany_katalog_auth(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))


def test_czy_haslo_ustawione_false_przed_ustawieniem():
    assert auth.czy_haslo_ustawione() is False


def test_ustaw_haslo_potem_weryfikacja_poprawnym_przechodzi():
    auth.ustaw_haslo("MojeTajneHaslo123")
    assert auth.czy_haslo_ustawione() is True
    assert auth.zweryfikuj_haslo("MojeTajneHaslo123") is True


def test_weryfikacja_niepoprawnym_haslem_nie_przechodzi():
    auth.ustaw_haslo("MojeTajneHaslo123")
    assert auth.zweryfikuj_haslo("zle-haslo") is False


def test_zmiana_hasla_nadpisuje_stary_hash():
    auth.ustaw_haslo("stare-haslo")
    assert auth.zweryfikuj_haslo("stare-haslo") is True

    auth.ustaw_haslo("nowe-haslo")

    assert auth.zweryfikuj_haslo("nowe-haslo") is True
    assert auth.zweryfikuj_haslo("stare-haslo") is False


def test_uszkodzony_plik_auth_zwraca_false_nie_wyjatek(tmp_path):
    auth.ustaw_haslo("haslo")
    plik = auth._plik_auth()
    plik.write_text("to nie jest poprawny json", encoding="utf-8")

    assert auth.zweryfikuj_haslo("haslo") is False


def test_plik_auth_bez_pola_hash_hasla_zwraca_false():
    auth.ustaw_haslo("haslo")
    plik = auth._plik_auth()
    plik.write_text(json.dumps({"cos_innego": "wartosc"}), encoding="utf-8")

    assert auth.zweryfikuj_haslo("haslo") is False
