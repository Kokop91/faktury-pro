from typing import Callable

import customtkinter as ctk

from gui import api_client, styl
from gui.watki import uruchom_w_tle
from gui.widgets_pomocnicze import debounce_wyszukiwania

_WYSOKOSC_WIERSZA = 30


class WyborBudowy(ctk.CTkFrame):
    """Pole z autouzupelnianiem budowy + szybkim dodaniem nowej "w locie"
    (Faza 31) - PIERWSZY tego rodzaju widget w tym kodzie (kazdy dotychczasowy
    picker klienta/kontrahenta to goly CTkOptionMenu z pelna lista rekordow,
    bez wyszukiwania i bez dodawania w locie).

    Wysuwana lista podpowiedzi to CTkToplevel bez dekoracji, pozycjonowany
    pod polem tekstowym - zamykany na utrate fokusu (z krotkim opoznieniem,
    zeby klikniecie w wiersz podpowiedzi zdazylo sie zarejestrowac PRZED
    zamknieciem) albo po wybraniu/dodaniu budowy.

    `pobierz_id()` zwraca id WYLACZNIE gdy uzytkownik faktycznie wybral
    budowe z listy (albo dodal nowa) - kazda reczna edycja tekstu w polu
    zeruje dotychczasowe powiazanie (nie da sie "przypadkiem" zapisac
    dokumentu z budowa, ktorej nazwa juz nie zgadza sie z wpisanym tekstem)."""

    def __init__(
        self,
        master,
        wartosc_poczatkowa_id: int | None = None,
        wartosc_poczatkowa_nazwa: str | None = None,
        on_zmiana: Callable[[int | None], None] | None = None,
        **kwargs,
    ):
        super().__init__(master, fg_color="transparent", **kwargs)
        self._on_zmiana = on_zmiana or (lambda _id: None)
        self._budowa_id: int | None = wartosc_poczatkowa_id
        self._popup: ctk.CTkToplevel | None = None
        self._sugestie: list[dict] = []

        self._pole = ctk.CTkEntry(
            self, font=styl.CZCIONKA_TRESC, placeholder_text="Szukaj lub wpisz nazwę budowy..."
        )
        if wartosc_poczatkowa_nazwa:
            self._pole.insert(0, wartosc_poczatkowa_nazwa)
        self._pole.pack(fill="x")
        self._pole.bind("<KeyRelease>", self._na_wpisanie)
        self._pole.bind("<FocusIn>", lambda _z: self._zaladuj_podpowiedzi())
        self._pole.bind("<FocusOut>", lambda _z: self.after(150, self._sprobuj_zamknij))

        self._odswiez_debounced = debounce_wyszukiwania(self, self._zaladuj_podpowiedzi, 250)

    def _na_wpisanie(self, _zdarzenie=None) -> None:
        self._budowa_id = None
        self._on_zmiana(None)
        self._odswiez_debounced()

    def _zaladuj_podpowiedzi(self) -> None:
        fraza = self._pole.get().strip()

        def zadanie():
            return api_client.pobierz_budowy(fraza=fraza or None, limit=8)

        def sukces(wyniki: list[dict]) -> None:
            self._sugestie = wyniki
            self._pokaz_popup(fraza)

        def blad(_e: api_client.ApiError) -> None:
            # Best-effort - blad podpowiedzi nie moze zablokowac reszty formularza.
            pass

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _pokaz_popup(self, fraza: str) -> None:
        self._zamknij_popup()
        if not self._sugestie and not fraza:
            return
        if not self.winfo_exists():
            return

        dokladne_dopasowanie = any(b["nazwa"].lower() == fraza.lower() for b in self._sugestie)
        pokaz_dodaj = bool(fraza) and not dokladne_dopasowanie

        self._popup = ctk.CTkToplevel(self)
        self._popup.overrideredirect(True)
        self._popup.configure(fg_color=styl.KOLOR_KARTA)
        self._popup.attributes("-topmost", True)

        ramka = ctk.CTkFrame(
            self._popup, fg_color=styl.KOLOR_KARTA, border_width=1,
            border_color=styl.KOLOR_OBRAMOWANIE, corner_radius=styl.PROMIEN_NAROZNIKA,
        )
        ramka.pack(fill="both", expand=True)

        for budowa in self._sugestie:
            ctk.CTkButton(
                ramka, text=budowa["nazwa"], anchor="w", font=styl.CZCIONKA_TRESC,
                fg_color="transparent", hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                text_color=styl.KOLOR_TEKST_GLOWNY, height=_WYSOKOSC_WIERSZA,
                command=lambda b=budowa: self._wybierz(b),
            ).pack(fill="x", padx=2, pady=1)

        if pokaz_dodaj:
            ctk.CTkButton(
                ramka, text=f"+ Dodaj budowę „{fraza}”", anchor="w", font=styl.CZCIONKA_TRESC,
                fg_color="transparent", hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                text_color=styl.KOLOR_AKCENT, height=_WYSOKOSC_WIERSZA,
                command=self._dodaj_nowa,
            ).pack(fill="x", padx=2, pady=1)

        liczba_wierszy = len(self._sugestie) + (1 if pokaz_dodaj else 0)
        x = self._pole.winfo_rootx()
        y = self._pole.winfo_rooty() + self._pole.winfo_height() + 2
        szerokosc = max(self._pole.winfo_width(), 220)
        wysokosc = max(1, liczba_wierszy) * (_WYSOKOSC_WIERSZA + 3) + 6
        self._popup.geometry(f"{szerokosc}x{wysokosc}+{x}+{y}")

    def _wybierz(self, budowa: dict) -> None:
        self._budowa_id = budowa["id"]
        self._pole.delete(0, "end")
        self._pole.insert(0, budowa["nazwa"])
        self._zamknij_popup()
        self._on_zmiana(self._budowa_id)

    def _dodaj_nowa(self) -> None:
        fraza = self._pole.get().strip()
        self._zamknij_popup()
        from gui.windows.formularz_budowy import FormularzBudowy

        FormularzBudowy(self, on_zapisano=self._wybierz, nazwa_poczatkowa=fraza)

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

    def pobierz_id(self) -> int | None:
        return self._budowa_id

    def ustaw(self, budowa_id: int | None, nazwa: str | None) -> None:
        self._budowa_id = budowa_id
        self._pole.delete(0, "end")
        if nazwa:
            self._pole.insert(0, nazwa)
