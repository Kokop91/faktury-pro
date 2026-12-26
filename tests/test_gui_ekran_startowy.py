"""Ekrany startowe zajmuja caly obszar roboczy (bez zaslaniania paska zadan).

Prawdziwe okna Tk z prawdziwym mainloop - okno miga na ekranie przez ulamek
sekundy. Tylko Windows.
"""

import sys
import tkinter as tk

import pytest

from gui import geometria, nastawienia, profile_rejestr
from gui.windows.ekran_logowania import _EkranLogowania
from gui.windows.ekran_startu import _EkranStartu
from gui.windows.ekran_wyboru_profilu import _EkranWyboruProfilu
from gui.windows.glowne_okno import GlowneOkno
from gui.windows.kreator_pierwszego_uruchomienia import _Kreator

pytestmark = pytest.mark.skipif(not sys.platform.startswith("win"), reason="tylko Windows")


def _zmierz(okno):
    """Uruchamia mainloop jak w aplikacji i mierzy okno po ustabilizowaniu."""
    wynik = {}

    def pomiar():
        lewo, gora, szer, wys = geometria.obszar_roboczy(okno)
        kolumna = okno.winfo_children()[-1]
        wynik.update(
            stan=okno.state(),
            x=okno.winfo_rootx() - lewo,
            szer=okno.winfo_width(),
            dol=okno.winfo_rooty() + okno.winfo_height() - (gora + wys),
            obszar_szer=szer,
            obszar_wys=wys,
            wys=okno.winfo_height(),
            kolumna_srodek=kolumna.winfo_x() + kolumna.winfo_width() / 2,
            kolumna_szer=kolumna.winfo_width(),
        )
        okno.destroy()

    # Licznik rusza dopiero w petli: customtkinter przy starcie wola update(),
    # ktore na obciazonej maszynie zdazyloby zamknac okno w polowie otwierania.
    okno.after(100, lambda: okno.after(1500, pomiar))
    okno.mainloop()
    return wynik


@pytest.mark.parametrize(
    "fabryka",
    [
        _EkranWyboruProfilu,
        _EkranLogowania,
        _EkranStartu,
        lambda: _Kreator(firma_istnieje=False, haslo_ustawione=False),
    ],
    ids=["wybor_firmy", "logowanie", "pasek_startu", "kreator"],
)
def test_ekran_startowy_na_caly_obszar_roboczy(fabryka, monkeypatch):
    monkeypatch.setattr(profile_rejestr, "wczytaj_wszystkie", lambda: [])
    try:
        okno = fabryka()
    except tk.TclError as e:
        pytest.skip(f"Brak ekranu dla Tk: {e}")

    w = _zmierz(okno)

    assert w["stan"] == "zoomed"
    assert abs(w["x"]) <= 2 and abs(w["szer"] - w["obszar_szer"]) <= 4
    assert w["dol"] <= 2  # pasek zadan odsloniety
    assert w["wys"] > w["obszar_wys"] * 0.9
    # Tresc wysrodkowana, nie rozciagnieta na caly monitor.
    assert abs(w["kolumna_srodek"] - w["szer"] / 2) <= 2
    assert w["kolumna_szer"] < w["szer"] * 0.7


@pytest.mark.parametrize("stan, zapisuje", [("zoomed", False), ("normal", True)])
def test_zmaksymalizowany_rozmiar_nie_nadpisuje_zapamietanego(stan, zapisuje, monkeypatch):
    zapisane = []
    monkeypatch.setattr(nastawienia, "zapisz", lambda k, v: zapisane.append(v))

    class Okno:
        def state(self):
            return stan

        def geometry(self):
            return "1150x720+10+10"

    GlowneOkno.zapisz_geometrie(Okno())

    assert bool(zapisane) is zapisuje
