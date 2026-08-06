from typing import Callable

import customtkinter as ctk

from gui import api_client, styl
from gui.watki import uruchom_w_tle
from gui.widgets_pomocnicze import debounce_wyszukiwania

# (klucz_typu, tytul_sekcji, klucz_w_odpowiedzi_api, formatuj_wiersz)
_SEKCJE: list[tuple[str, str, str, Callable[[dict], str]]] = [
    ("faktura", "Faktury", "faktury", lambda w: f"{w['numer']} — {w['klient_nazwa']}"),
    ("oferta", "Oferty", "oferty", lambda w: f"{w['numer']} — {w['klient_nazwa']}"),
    ("dokument_magazynowy", "Dokumenty magazynowe", "dokumenty_magazynowe", lambda w: w["numer"]),
    (
        "zamowienie", "Zamówienia do dostawcy", "zamowienia_do_dostawcy",
        lambda w: f"{w['numer']} — {w['dostawca_nazwa']}",
    ),
    ("klient", "Klienci", "klienci", lambda w: w["nazwa"]),
    ("budowa", "Budowy", "budowy", lambda w: w["nazwa"]),
]

_WYSOKOSC_WIERSZA = 28
_WYSOKOSC_NAGLOWKA_SEKCJI = 26
_SZEROKOSC_POPUP = 360
_WYSOKOSC_POPUP_MAX = 420


class PasekGorny(ctk.CTkFrame):
    """Pasek wyszukiwania globalnego (Faza 32) - jedyny stale widoczny pasek
    nad kontenerem widokow (glowne_okno.py nie mial go wczesniej). Panel
    wynikow to CTkToplevel bez dekoracji pozycjonowany pod polem - NIE
    stos instancji Tabela (kazda niesie wlasny naglowek/sortowanie/siatke
    kolumn, zbedne dla kilkuwierszowej podpowiedzi, a szesc przewijanych
    Tabela naraz w malym popupie byloby gorszym UX niz jeden plaski panel
    z naglowkami sekcji)."""

    def __init__(self, master, on_otworz_wynik: Callable[[str, dict], None]):
        super().__init__(master, fg_color=styl.KOLOR_KARTA, corner_radius=0)
        self._on_otworz_wynik = on_otworz_wynik
        self._popup: ctk.CTkToplevel | None = None

        self._pole = ctk.CTkEntry(
            self, font=styl.CZCIONKA_TRESC, width=340,
            placeholder_text="Szukaj (Ctrl+Shift+F)...",
        )
        self._pole.pack(side="left", padx=styl.ODSTEP_DUZY, pady=styl.ODSTEP_MALY)
        self._pole.bind("<KeyRelease>", debounce_wyszukiwania(self, self._wyszukaj, 250))
        self._pole.bind("<FocusOut>", lambda _z: self.after(150, self._sprobuj_zamknij))
        self._pole.bind("<Escape>", lambda _z: self._zamknij_popup())

    def fokus(self) -> None:
        self._pole.focus_set()
        self._pole.select_range(0, "end")

    def _wyszukaj(self) -> None:
        fraza = self._pole.get().strip()
        if len(fraza) < 2:
            self._zamknij_popup()
            return

        def zadanie():
            return api_client.wyszukaj(fraza)

        def sukces(wynik: dict) -> None:
            self._pokaz_wyniki(wynik)

        def blad(_e: api_client.ApiError) -> None:
            # Best-effort - blad wyszukiwania nie moze wywalic reszty appki,
            # po prostu nie pokazuje podpowiedzi.
            self._zamknij_popup()

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _pokaz_wyniki(self, wynik: dict) -> None:
        self._zamknij_popup()
        if not self.winfo_exists():
            return

        sekcje_niepuste = [
            (typ, tytul, wynik.get(klucz) or [], formatuj)
            for typ, tytul, klucz, formatuj in _SEKCJE
            if wynik.get(klucz)
        ]
        if not sekcje_niepuste:
            return

        self._popup = ctk.CTkToplevel(self)
        self._popup.overrideredirect(True)
        self._popup.attributes("-topmost", True)

        kontener = ctk.CTkScrollableFrame(
            self._popup, fg_color=styl.KOLOR_KARTA, border_width=1,
            border_color=styl.KOLOR_OBRAMOWANIE, corner_radius=styl.PROMIEN_NAROZNIKA,
        )
        kontener.pack(fill="both", expand=True)

        wysokosc_tresci = 8
        for typ, tytul, elementy, formatuj in sekcje_niepuste:
            ctk.CTkLabel(
                kontener, text=tytul, font=styl.CZCIONKA_ETYKIETA,
                text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
            ).pack(fill="x", padx=6, pady=(6, 2))
            wysokosc_tresci += _WYSOKOSC_NAGLOWKA_SEKCJI
            for element in elementy:
                ctk.CTkButton(
                    kontener, text=formatuj(element), anchor="w", font=styl.CZCIONKA_TRESC,
                    fg_color="transparent", hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                    text_color=styl.KOLOR_TEKST_GLOWNY, height=_WYSOKOSC_WIERSZA,
                    command=lambda t=typ, el=element: self._wybierz(t, el),
                ).pack(fill="x", padx=4, pady=1)
                wysokosc_tresci += _WYSOKOSC_WIERSZA + 2

        x = self._pole.winfo_rootx()
        y = self._pole.winfo_rooty() + self._pole.winfo_height() + 4
        wysokosc = min(_WYSOKOSC_POPUP_MAX, wysokosc_tresci)
        self._popup.geometry(f"{_SZEROKOSC_POPUP}x{wysokosc}+{x}+{y}")

    def _wybierz(self, typ: str, element: dict) -> None:
        self._zamknij_popup()
        self._on_otworz_wynik(typ, element)

    def _sprobuj_zamknij(self) -> None:
        if self._popup is None:
            return
        try:
            skupiony = self.focus_get()
        except (KeyError, RuntimeError):
            skupiony = None
        if skupiony is not None and str(skupiony).startswith(str(self._popup)):
            return
        self._zamknij_popup()

    def _zamknij_popup(self) -> None:
        if self._popup is not None:
            try:
                self._popup.destroy()
            except Exception:
                pass
            self._popup = None
