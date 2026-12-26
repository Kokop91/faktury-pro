import tkinter as tk
from tkinter.font import Font
from typing import Any, Callable

import customtkinter as ctk

from gui import styl

TEKST_BRAK_DANYCH = "Brak danych do wyświetlenia."
TEKST_LADOWANIA = "Ładowanie..."
WIELOKROPEK = "…"
# Najmniejsza czcionka i szerokosc skracanej kolumny przy dopasowywaniu.
MIN_ROZMIAR_CZCIONKI = 9
MIN_SZEROKOSC_SKRACANEJ = 110
# Ile razy ponowic pomiar, zanim Tk ulozy swiezo dodane komorki.
MAKS_PONOWIEN_POMIARU = 50


def _skroc(tekst: str, font: Font, szerokosc: int) -> str:
    """Tekst w jednym wierszu, z wielokropkiem, gdy nie miesci sie w `szerokosc`."""
    tekst = " ".join(tekst.split())
    if font.measure(tekst) <= szerokosc:
        return tekst
    dol, gora = 0, len(tekst)
    while dol < gora:
        srodek = (dol + gora + 1) // 2
        if font.measure(tekst[:srodek].rstrip() + WIELOKROPEK) <= szerokosc:
            dol = srodek
        else:
            gora = srodek - 1
    return tekst[:dol].rstrip() + WIELOKROPEK


def _bez_waluty(tekst: str) -> str:
    """'1 234,00 PLN' -> waluta w drugim wierszu; inne teksty bez zmian."""
    liczba, _, waluta = tekst.rpartition(" ")
    if liczba[-1:].isdigit() and len(waluta) == 3 and waluta.isupper():
        return f"{liczba}\n{waluta}"
    return tekst


def _w_dwoch_wierszach(tekst: str) -> str:
    """Dluzszy napis z kilku slow ('Data wystawienia') lamie w polowie;
    liczby, daty i kwoty (z cyframi) zostaja w calosci."""
    if len(tekst) <= 9 or " " not in tekst or any(z.isdigit() for z in tekst):
        return tekst
    spacje = [i for i, z in enumerate(tekst) if z == " "]
    podzial = min(spacje, key=lambda i: abs(i - len(tekst) / 2))
    return f"{tekst[:podzial]}\n{tekst[podzial + 1:]}"


def _pokaz_dymek(etykieta: ctk.CTkLabel) -> None:
    """Pelna tresc skroconej komorki po najechaniu kursorem."""
    _ukryj_dymek(etykieta)
    if not getattr(etykieta, "pelny_tekst", None):
        return
    dymek = tk.Toplevel(etykieta)
    dymek.wm_overrideredirect(True)
    dymek.wm_geometry(f"+{etykieta.winfo_rootx()}+{etykieta.winfo_rooty() + etykieta.winfo_height()}")
    tk.Label(
        dymek, text=etykieta.pelny_tekst, justify="left", wraplength=600,
        relief="solid", borderwidth=1, padx=6, pady=3,
    ).pack()
    etykieta.dymek = dymek


def _ukryj_dymek(etykieta: ctk.CTkLabel) -> None:
    dymek = getattr(etykieta, "dymek", None)
    if dymek is not None:
        etykieta.dymek = None
        dymek.destroy()


class Tabela(ctk.CTkScrollableFrame):
    """Reuzywalny komponent tabeli: jeden plaski grid (naglowek + wiersze danych),
    zeby kolumny naglowka i wierszy byly zawsze idealnie wyrownane. Klik w wiersz
    dziala tylko gdy podano on_wiersz_kliknij (np. tabela klientow jest nieklikalna).

    `sortowalne=True` (Faza 16C) wlacza klikalne naglowki kolumn - klikniecie
    sortuje po surowej wartosci `wiersz[klucz]`, chyba ze podano funkcje w
    `klucze_sortowania` (dla kolumn wyliczanych przez formater, np. nazwa
    klienta z klient_id). `on_zmiana_sortowania(klucz, malejaco)` pozwala
    wolajacemu zapisac ostatnie sortowanie (persystencja stanu widoku).

    `zaznaczalne=True` (Faza 12D) dokleja z lewej strony kolumne checkboxow
    (plus zbiorczy checkbox "zaznacz wszystko" w naglowku) - do akcji
    zbiorczych (np. "Wyslij zaznaczone do KSeF"). Kazdy wiersz musi miec
    klucz "id". `zaznaczalne_dla(wiersz)` (opcjonalne) pozwala wylaczyc
    checkbox dla wierszy, dla ktorych akcja zbiorcza nie ma sensu (np.
    faktura robocza) - domyslnie wszystkie wiersze sa zaznaczalne.
    `on_zmiana_zaznaczenia()` jest wolane po kazdej zmianie (pojedynczej albo
    zbiorczej), zeby wolajacy mogl np. zaktualizowac stan przycisku akcji.

    `kolumna_skracana` (klucz kolumny, np. "nazwa") wlacza dopasowanie do
    szerokosci: kwoty zawsze w calosci (w razie braku miejsca waluta spada do
    drugiego wiersza, potem maleje czcionka), a ta kolumna dostaje reszte
    miejsca i skraca tekst wielokropkiem (pelna tresc w dymku).

    Gdy kolumny mimo to sie nie mieszcza, kazda tabela dostaje poziomy pasek
    przewijania - nic nie jest ucinane."""

    def __init__(
        self,
        master,
        kolumny: list[tuple[str, str, int]],
        on_wiersz_kliknij: Callable[[dict], None] | None = None,
        sortowalne: bool = False,
        sortowanie_poczatkowe: tuple[str, bool] | None = None,
        on_zmiana_sortowania: Callable[[str, bool], None] | None = None,
        zaznaczalne: bool = False,
        zaznaczalne_dla: Callable[[dict], bool] | None = None,
        on_zmiana_zaznaczenia: Callable[[], None] | None = None,
        kolumna_skracana: str | None = None,
        **kwargs,
    ):
        kwargs.setdefault("fg_color", styl.KOLOR_KARTA)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", styl.KOLOR_OBRAMOWANIE)
        super().__init__(master, **kwargs)
        self.kolumny = kolumny
        self.on_wiersz_kliknij = on_wiersz_kliknij
        self.sortowalne = sortowalne
        self.on_zmiana_sortowania = on_zmiana_sortowania
        self.zaznaczalne = zaznaczalne
        self.zaznaczalne_dla = zaznaczalne_dla
        self.on_zmiana_zaznaczenia = on_zmiana_zaznaczenia
        self._przesuniecie = 1 if self.zaznaczalne else 0
        self._sort_klucz, self._sort_malejaco = sortowanie_poczatkowe or (None, False)
        self._wiersze: list[list[ctk.CTkLabel]] = []
        self._checkboxy_wierszy: list[ctk.CTkCheckBox] = []
        self._placeholder: ctk.CTkLabel | None = None
        self._indeks_zaznaczony: int | None = None
        self._indeks_pod_kursorem: int | None = None
        self._naglowki: dict[str, ctk.CTkLabel] = {}
        self._zmienne_zaznaczenia: dict[Any, ctk.BooleanVar] = {}
        self._zaznaczalne_flagi: dict[Any, bool] = {}
        self._checkbox_zaznacz_wszystko: ctk.CTkCheckBox | None = None

        self._ostatnie_wiersze: list[dict] = []
        self._ostatnie_formatery: dict[str, Callable[[dict], str]] = {}
        self._ostatnie_kolory: dict[str, Callable[[dict], str]] = {}
        self._ostatnie_klucze_sortowania: dict[str, Callable[[dict], Any]] = {}

        if self.zaznaczalne:
            self.grid_columnconfigure(0, weight=0)
        for indeks, (_klucz, _etykieta, waga) in enumerate(kolumny):
            self.grid_columnconfigure(indeks + self._przesuniecie, weight=waga)

        self._zbuduj_naglowek()

        self.kolumna_skracana = kolumna_skracana
        self._teksty: list[list[str]] = []
        self._zadanie_kolumn = None
        self._zadanie_szerokosci = None
        self._dopasowana_dla: tuple[int, float] | None = None
        self._ponowienia_pomiaru = 0
        self._potrzebna_szerokosc: int | None = None
        self._pasek_poziomy = ctk.CTkScrollbar(
            self._parent_frame, orientation="horizontal", command=self._parent_canvas.xview
        )
        self._parent_canvas.configure(xscrollcommand=self._pasek_poziomy.set)
        self._parent_canvas.bind("<Configure>", lambda _z: self._zaplanuj_dopasowanie(), add="+")

    def _fit_frame_dimensions_to_canvas(self, _zdarzenie) -> None:
        # Nadpisuje CTkScrollableFrame: tresc nie jest sciskana ponizej swojej
        # szerokosci (grid ucinalby wtedy kolumny).
        self._dopasuj_szerokosc()

    def _dopasuj_szerokosc(self) -> None:
        if self._zadanie_szerokosci is not None:
            self.after_cancel(self._zadanie_szerokosci)
            self._zadanie_szerokosci = None
        widoczne = self._parent_canvas.winfo_width()
        if widoczne <= 1:
            return
        potrzebne = self.winfo_reqwidth()
        self._parent_canvas.itemconfigure(self._create_window_id, width=max(widoczne, potrzebne))
        if potrzebne > widoczne:
            odstep = round(styl.ODSTEP_MIKRO * self._get_widget_scaling())
            self._pasek_poziomy.grid(row=2, column=0, sticky="ew", padx=odstep, pady=(0, odstep))
        else:
            self._pasek_poziomy.grid_remove()
            self._parent_canvas.xview_moveto(0)
        # Tk mogl jeszcze nie przeliczyc komorek - sprawdzamy do ustabilizowania.
        if potrzebne != self._potrzebna_szerokosc:
            self._potrzebna_szerokosc = potrzebne
            self._zadanie_szerokosci = self.after(20, self._dopasuj_szerokosc)

    def _zaplanuj_dopasowanie(self) -> None:
        if self._zadanie_kolumn is None:
            self._zadanie_kolumn = self.after_idle(self._dopasuj)

    def _dopasuj(self) -> None:
        self._zadanie_kolumn = None
        if self.kolumna_skracana is not None and not self._dopasuj_kolumny():
            if self._ponowienia_pomiaru < MAKS_PONOWIEN_POMIARU:
                self._ponowienia_pomiaru += 1
                self._zadanie_kolumn = self.after(20, self._dopasuj)
                return
        self._ponowienia_pomiaru = 0
        # Chwile pozniej, gdy Tk przeliczy juz wymagana szerokosc komorek.
        if self._zadanie_szerokosci is None:
            self._zadanie_szerokosci = self.after(20, self._dopasuj_szerokosc)

    def _dopasuj_kolumny(self) -> bool:
        """False: komorki nie maja jeszcze rozmiaru, pomiar trzeba ponowic."""
        dostepne = self._parent_canvas.winfo_width()
        if dostepne <= 1 or not self._wiersze:
            return True
        skala = self._get_widget_scaling()
        if self._dopasowana_dla == (dostepne, skala):
            return True
        probka = self._wiersze[0][0]
        if probka.winfo_reqwidth() <= max(1, probka._label.winfo_reqwidth() - 1) or any(
            c.winfo_reqwidth() <= 1 for c in self._checkboxy_wierszy
        ):
            return False
        self._dopasowana_dla = (dostepne, skala)
        # Kolumna checkboxow zabiera swoje miejsce przed pozostalymi.
        zajete = 0
        if self.zaznaczalne:
            zajete = max(
                c.winfo_reqwidth()
                for c in (self._checkbox_zaznacz_wszystko, *self._checkboxy_wierszy)
            ) + 2 * round(styl.ODSTEP_RAMKA_TABELI * skala)
        # Wszystko, co komorka zajmuje poza samym tekstem (marginesy, odstepy).
        font_probki = probka._label.cget("font")
        linie = str(probka._label.cget("text")).split("\n")
        narzut = probka.winfo_reqwidth() - max(Font(self, font=font_probki).measure(l) for l in linie)
        narzut += 2 * round(styl.ODSTEP_RAMKA_TABELI * skala) + 1
        skracana = [k for k, _e, _w in self.kolumny].index(self.kolumna_skracana)
        rodzina, bazowy = styl.CZCIONKA_TRESC[:2]
        naglowki = [self._naglowki[k] for k, _e, _w in self.kolumny]
        teksty_naglowkow = self._teksty_naglowka()

        # Najpierw cala czcionka (waluta obok, potem pod spodem), potem mniejsza.
        for rozmiar, lamana in (
            (r, l) for r in range(bazowy, MIN_ROZMIAR_CZCIONKI - 1, -1) for l in (False, True)
        ):
            font = Font(self, family=rodzina, size=-round(rozmiar * skala))
            gruby = Font(self, family=rodzina, size=-round(rozmiar * skala), weight="bold")
            komorki = [
                [
                    t if not lamana or i == skracana else _w_dwoch_wierszach(_bez_waluty(t))
                    for i, t in enumerate(wiersz)
                ]
                for wiersz in self._teksty
            ]
            napisy = [_w_dwoch_wierszach(t) if lamana else t for t in teksty_naglowkow]
            szerokosci = [
                max(
                    *(gruby.measure(l) for l in napisy[i].split("\n")),
                    *(font.measure(l) for w in komorki for l in w[i].split("\n")),
                ) + narzut
                for i in range(len(self.kolumny))
            ]
            reszta = dostepne - zajete - sum(s for i, s in enumerate(szerokosci) if i != skracana)
            minimum = min(szerokosci[skracana], round(MIN_SZEROKOSC_SKRACANEJ * skala))
            if reszta >= minimum:
                break

        limit = max(reszta, minimum) - narzut
        for naglowek, napis in zip(naglowki, napisy):
            naglowek.configure(text=napis, font=(rodzina, rozmiar, "bold"), justify="left")
        for wiersz, etykiety in zip(komorki, self._wiersze):
            for indeks, (tekst, etykieta) in enumerate(zip(wiersz, etykiety)):
                etykieta.pelny_tekst = None
                if indeks == skracana:
                    skrocony = _skroc(tekst, font, limit)
                    if skrocony != tekst:
                        etykieta.pelny_tekst = tekst
                    tekst = skrocony
                if etykieta.cget("text") != tekst or etykieta.cget("font") != (rodzina, rozmiar):
                    etykieta.configure(text=tekst, font=(rodzina, rozmiar), justify="left")
        return True

    def destroy(self):
        if self._zadanie_kolumn is not None:
            self.after_cancel(self._zadanie_kolumn)
            self._zadanie_kolumn = None
        if self._zadanie_szerokosci is not None:
            self.after_cancel(self._zadanie_szerokosci)
            self._zadanie_szerokosci = None
        super().destroy()

    def _zbuduj_naglowek(self) -> None:
        if self.zaznaczalne:
            self._checkbox_zaznacz_wszystko = ctk.CTkCheckBox(
                self,
                text="",
                width=20,
                fg_color=styl.KOLOR_AKCENT,
                hover_color=styl.KOLOR_AKCENT_HOVER,
                command=self._przelacz_wszystkie,
            )
            self._checkbox_zaznacz_wszystko.grid(
                row=0, column=0, sticky="nsew",
                padx=styl.ODSTEP_RAMKA_TABELI, pady=(0, styl.ODSTEP_RAMKA_TABELI),
            )

        for indeks, (klucz, _etykieta, _waga) in enumerate(self.kolumny):
            label = ctk.CTkLabel(
                self,
                text="",
                font=styl.CZCIONKA_TRESC_POGRUBIONA,
                fg_color=styl.KOLOR_NAGLOWEK_TABELI,
                text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
                anchor="w",
                padx=styl.ODSTEP_MALY,
                pady=styl.ODSTEP_MALY,
                cursor="hand2" if self.sortowalne else "",
            )
            label.grid(
                row=0,
                column=indeks + self._przesuniecie,
                sticky="nsew",
                padx=0,
                pady=(0, styl.ODSTEP_RAMKA_TABELI),
            )
            if self.sortowalne:
                label.bind("<Button-1>", lambda _z, k=klucz: self._kliknieto_naglowek(k))
            self._naglowki[klucz] = label
        self._odswiez_teksty_naglowka()

    def _teksty_naglowka(self) -> list[str]:
        teksty = []
        for klucz, etykieta, _waga in self.kolumny:
            if self.sortowalne and klucz == self._sort_klucz:
                etykieta += " ▼" if self._sort_malejaco else " ▲"
            teksty.append(etykieta)
        return teksty

    def _odswiez_teksty_naglowka(self) -> None:
        for (klucz, _e, _w), tekst in zip(self.kolumny, self._teksty_naglowka()):
            self._naglowki[klucz].configure(text=tekst)

    def _kliknieto_naglowek(self, klucz: str) -> None:
        if self._sort_klucz == klucz:
            self._sort_malejaco = not self._sort_malejaco
        else:
            self._sort_klucz = klucz
            self._sort_malejaco = False
        if self.on_zmiana_sortowania:
            self.on_zmiana_sortowania(self._sort_klucz, self._sort_malejaco)
        self.ustaw_dane(
            self._ostatnie_wiersze, self._ostatnie_formatery, self._ostatnie_kolory,
            self._ostatnie_klucze_sortowania,
        )

    def _posortowane(self, wiersze: list[dict]) -> list[dict]:
        if not self.sortowalne or self._sort_klucz is None or not wiersze:
            return wiersze

        wyciagnij = self._ostatnie_klucze_sortowania.get(
            self._sort_klucz, lambda w: w.get(self._sort_klucz)
        )

        def klucz_sort(wiersz: dict):
            wartosc = wyciagnij(wiersz)
            return (wartosc is None, str(type(wartosc)), wartosc)

        try:
            return sorted(wiersze, key=klucz_sort, reverse=self._sort_malejaco)
        except TypeError:
            return sorted(
                wiersze,
                key=lambda w: str(wyciagnij(w) or "").lower(),
                reverse=self._sort_malejaco,
            )

    def pokaz_ladowanie(self) -> None:
        """Protokol WskaznikLadowania (gui/watki.py) - wywolywane automatycznie
        przez uruchom_w_tle tuz przed startem zadania w tle."""
        self._ustaw_placeholder(TEKST_LADOWANIA)

    def ukryj_ladowanie(self) -> None:
        """Druga polowa protokolu - w praktyce sciezka sukcesu od razu nadpisuje
        widok swiezymi danymi przez ustaw_dane(), wiec to ma znaczenie glownie
        przy bledzie (zeby napis 'Ladowanie...' nie zostal na stale)."""
        if self._placeholder is not None and not self._wiersze:
            self._ustaw_placeholder(TEKST_BRAK_DANYCH)

    def _usun_wiersze(self) -> None:
        for wiersz_etykiet in self._wiersze:
            for etykieta in wiersz_etykiet:
                etykieta.destroy()
        for checkbox in self._checkboxy_wierszy:
            checkbox.destroy()
        self._wiersze = []
        self._indeks_pod_kursorem = None
        self._teksty = []
        self._checkboxy_wierszy = []
        self._zmienne_zaznaczenia = {}
        self._dopasowana_dla = None
        self._ponowienia_pomiaru = 0
        # Nowe wiersze sa zawsze odznaczone - wolajacy musi sie o tym
        # dowiedziec, inaczej licznik i przycisk akcji zostana ze starym stanem.
        if self._checkbox_zaznacz_wszystko is not None:
            self._checkbox_zaznacz_wszystko.deselect()
        if self.zaznaczalne and self.on_zmiana_zaznaczenia:
            self.on_zmiana_zaznaczenia()

    def _ustaw_placeholder(self, tekst: str) -> None:
        self._usun_wiersze()
        if self._placeholder is not None:
            self._placeholder.destroy()
        self._placeholder = ctk.CTkLabel(
            self,
            text=tekst,
            font=styl.CZCIONKA_TRESC,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
        )
        self._placeholder.grid(
            row=1, column=0, columnspan=len(self.kolumny) + self._przesuniecie, pady=styl.ODSTEP_DUZY
        )
        self._indeks_zaznaczony = None
        if hasattr(self, "_zadanie_kolumn"):
            self._zaplanuj_dopasowanie()
        # BRAK odswiez_obszar_przewijania tutaj - patrz uzasadnienie w ustaw_dane ponizej.

    def ustaw_dane(
        self,
        wiersze: list[dict],
        formatery: dict[str, Callable[[dict], str]] | None = None,
        kolory: dict[str, Callable[[dict], str]] | None = None,
        klucze_sortowania: dict[str, Callable[[dict], Any]] | None = None,
    ) -> None:
        formatery = formatery or {}
        kolory = kolory or {}
        self._ostatnie_wiersze = wiersze
        self._ostatnie_formatery = formatery
        self._ostatnie_kolory = kolory
        self._ostatnie_klucze_sortowania = klucze_sortowania or {}
        self._odswiez_teksty_naglowka()
        wiersze = self._posortowane(wiersze)

        self._usun_wiersze()
        self._zaznaczalne_flagi = {}
        if self._placeholder is not None:
            self._placeholder.destroy()
            self._placeholder = None
        self._indeks_zaznaczony = None

        if not wiersze:
            self._ustaw_placeholder(TEKST_BRAK_DANYCH)
            return

        for indeks_wiersza, wiersz in enumerate(wiersze):
            kolor_tla = self._kolor_wiersza(indeks_wiersza)

            if self.zaznaczalne:
                mozna_zaznaczyc = self.zaznaczalne_dla(wiersz) if self.zaznaczalne_dla else True
                zmienna = ctk.BooleanVar(value=False)
                self._zmienne_zaznaczenia[wiersz["id"]] = zmienna
                self._zaznaczalne_flagi[wiersz["id"]] = mozna_zaznaczyc
                checkbox = ctk.CTkCheckBox(
                    self,
                    text="",
                    width=20,
                    fg_color=styl.KOLOR_AKCENT,
                    hover_color=styl.KOLOR_AKCENT_HOVER,
                    variable=zmienna,
                    state="normal" if mozna_zaznaczyc else "disabled",
                    command=self._na_zmiane_pojedynczego_zaznaczenia,
                )
                checkbox.grid(
                    row=indeks_wiersza + 1, column=0, sticky="nsew",
                    padx=styl.ODSTEP_RAMKA_TABELI, pady=styl.ODSTEP_RAMKA_TABELI,
                )
                self._checkboxy_wierszy.append(checkbox)

            etykiety_w_wierszu = []
            for indeks_kolumny, (klucz, _etykieta, _waga) in enumerate(self.kolumny):
                formater = formatery.get(klucz)
                if formater:
                    tekst = formater(wiersz)
                else:
                    wartosc = wiersz.get(klucz)
                    tekst = "" if wartosc is None else str(wartosc)
                kolor_formater = kolory.get(klucz)
                kolor_tekstu = (
                    kolor_formater(wiersz) if kolor_formater else styl.KOLOR_TEKST_GLOWNY
                )
                etykieta = ctk.CTkLabel(
                    self,
                    text=tekst,
                    font=styl.CZCIONKA_TRESC,
                    text_color=kolor_tekstu,
                    fg_color=kolor_tla,
                    anchor="w",
                    padx=styl.ODSTEP_MALY,
                    pady=styl.ODSTEP_MALY,
                )
                etykieta.grid(
                    row=indeks_wiersza + 1,
                    column=indeks_kolumny + self._przesuniecie,
                    sticky="nsew",
                    padx=0,
                    pady=(0, styl.ODSTEP_RAMKA_TABELI),
                )
                if self.on_wiersz_kliknij is not None:
                    etykieta.configure(cursor="hand2")
                    etykieta.bind("<Enter>", lambda _z, i=indeks_wiersza: self._najechano(i), add="+")
                    etykieta.bind("<Leave>", lambda _z, i=indeks_wiersza: self._zjechano(i), add="+")
                    etykieta.bind(
                        "<Button-1>",
                        lambda _zdarzenie, w=wiersz, i=indeks_wiersza: (
                            self._kliknieto_wiersz(w, i)
                        ),
                    )
                if self.kolumna_skracana == klucz:
                    etykieta.bind("<Enter>", lambda _z, e=etykieta: _pokaz_dymek(e), add="+")
                    etykieta.bind("<Leave>", lambda _z, e=etykieta: _ukryj_dymek(e), add="+")
                etykiety_w_wierszu.append(etykieta)
            self._wiersze.append(etykiety_w_wierszu)
            self._teksty.append([str(e.cget("text")) for e in etykiety_w_wierszu])

        self._zaplanuj_dopasowanie()

        # CELOWO bez odswiez_obszar_przewijania (Faza 27b wpiela je tutaj,
        # cofniete w tej sesji) - zmierzone na tabeli 200 wierszy: pojedyncze
        # wywolanie potrafilo zablokowac GUI na kilkanascie-dwadziescia
        # sekund. Przyczyna: CTkScrollbar._draw() (customtkinter, poza nasza
        # kontrola) samo wola kolejny update_idletasks() przy kazdej zmianie
        # scrollregion, wiec wymuszenie update_idletasks() tutaj kaskaduje
        # przez biblioteke i rosnie z liczba wierszy. Ryzyko, ktore
        # odswiez_obszar_przewijania mialo laowac (przewiniecie
        # utrzymujace sie w trakcie AKTYWNEGO przewijania uzytkownika,
        # podczas gdy dane doklejaja sie asynchronicznie w tle - patrz Faza
        # 27/27b w Ustawieniach/kreatorze/formularzach pozycji) tutaj nie
        # wystepuje - ustaw_dane wymienia WSZYSTKIE wiersze atomowo w jednym
        # wywolaniu na watku glownym, nie w trakcie zywej interakcji
        # przewijania, wiec bierny <Configure> CTkScrollableFrame (dziala
        # od razu po nastepnym idle) wystarcza.

    def _kolor_wiersza(self, indeks_wiersza: int) -> str:
        return (
            styl.KOLOR_WIERSZ_PARZYSTY
            if indeks_wiersza % 2 == 0
            else styl.KOLOR_WIERSZ_NIEPARZYSTY
        )

    def _kliknieto_wiersz(self, wiersz: dict, indeks: int) -> None:
        self._podswietl_wiersz(indeks)
        self.on_wiersz_kliknij(wiersz)

    def _podswietl_wiersz(self, indeks: int) -> None:
        poprzedni, self._indeks_zaznaczony = self._indeks_zaznaczony, indeks
        if poprzedni is not None:
            self._pomaluj_wiersz(poprzedni)
        self._pomaluj_wiersz(indeks)

    def _najechano(self, indeks: int) -> None:
        poprzedni, self._indeks_pod_kursorem = self._indeks_pod_kursorem, indeks
        if poprzedni != indeks:
            if poprzedni is not None:
                self._pomaluj_wiersz(poprzedni)
            self._pomaluj_wiersz(indeks)

    def _zjechano(self, indeks: int) -> None:
        # Przejscie do sasiedniej komorki tego samego wiersza to tez <Leave>,
        # wiec sprawdzamy dopiero po obsluzeniu nastepujacego po nim <Enter>.
        def sprawdz() -> None:
            if self._indeks_pod_kursorem != indeks or indeks >= len(self._wiersze):
                return
            x, y = self.winfo_pointerxy()
            pod_kursorem = self.winfo_containing(x, y)
            if pod_kursorem is not None and any(
                str(pod_kursorem).startswith(str(e) + ".") for e in self._wiersze[indeks]
            ):
                return
            self._indeks_pod_kursorem = None
            self._pomaluj_wiersz(indeks)

        self.after_idle(sprawdz)

    def _pomaluj_wiersz(self, indeks: int) -> None:
        if indeks >= len(self._wiersze):
            return
        if indeks == self._indeks_zaznaczony:
            kolor = styl.KOLOR_WIERSZ_ZAZNACZONY
        elif indeks == self._indeks_pod_kursorem:
            kolor = styl.KOLOR_WIERSZ_HOVER
        else:
            kolor = self._kolor_wiersza(indeks)
        for etykieta in self._wiersze[indeks]:
            etykieta.configure(fg_color=kolor)

    # -- zaznaczanie wierszy (Faza 12D - akcje zbiorcze) ---------------------

    def _przelacz_wszystkie(self) -> None:
        zaznacz = bool(self._checkbox_zaznacz_wszystko.get())
        for id_wiersza, zmienna in self._zmienne_zaznaczenia.items():
            # Wiersze wylaczone przez zaznaczalne_dla NIGDY nie sa zaznaczane -
            # "zaznacz wszystko" nie omija tego ograniczenia.
            if self._zaznaczalne_flagi.get(id_wiersza, True):
                zmienna.set(zaznacz)
        if self.on_zmiana_zaznaczenia:
            self.on_zmiana_zaznaczenia()

    def _na_zmiane_pojedynczego_zaznaczenia(self) -> None:
        if self.on_zmiana_zaznaczenia:
            self.on_zmiana_zaznaczenia()

    def pobierz_zaznaczone_id(self) -> list:
        return [id_wiersza for id_wiersza, zmienna in self._zmienne_zaznaczenia.items() if zmienna.get()]

    def wyczysc_zaznaczenie(self) -> None:
        for zmienna in self._zmienne_zaznaczenia.values():
            zmienna.set(False)
        if self._checkbox_zaznacz_wszystko is not None:
            self._checkbox_zaznacz_wszystko.deselect()
