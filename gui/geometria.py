"""Dopasowanie okien i ukladow do ekranu (skala Windows 100-200%).

customtkinter mnozy rozmiar z `geometry("WxH")` przez skale Windows, ale nie
sprawdza, czy wynik miesci sie na ekranie: 820x780 przy 150% to 1170 px
wysokosci na ekranie 1080 px. Ten modul przycina okna do obszaru roboczego
(ekran bez paska zadan), centruje je i daje uklady, w ktorych przyciski akcji
zostaja widoczne, a nadmiar tresci sie przewija.
"""

import copy
import sys
import tkinter as tk

import customtkinter as ctk

# Miejsce na ramke i pasek tytulu okna, w pikselach przy skali 100%.
MARGINES_RAMKI_X = 16
MARGINES_RAMKI_Y = 40


def obszar_roboczy(okno, punkt: tuple[int, int] | None = None) -> tuple[int, int, int, int]:
    """(lewo, gora, szerokosc, wysokosc) w fizycznych pikselach - monitor,
    na ktorym lezy `punkt`, a bez niego monitor okna nadrzednego."""
    if sys.platform.startswith("win"):
        import ctypes
        from ctypes import wintypes

        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        user32 = ctypes.WinDLL("user32")
        user32.MonitorFromPoint.restype = wintypes.HANDLE
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user32.MonitorFromWindow.restype = wintypes.HANDLE
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
        najblizszy = 2  # MONITOR_DEFAULTTONEAREST
        if punkt is not None:
            monitor = user32.MonitorFromPoint(wintypes.POINT(*punkt), najblizszy)
        else:
            rodzic = getattr(okno, "master", None)
            zrodlo = rodzic if rodzic is not None and rodzic.winfo_viewable() else okno
            monitor = user32.MonitorFromWindow(zrodlo.winfo_id(), najblizszy)
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            r = info.rcWork
            return r.left, r.top, r.right - r.left, r.bottom - r.top
    return 0, 0, okno.winfo_screenwidth(), okno.winfo_screenheight()


def maksymalny_rozmiar(obszar: tuple[int, int, int, int], skala: float) -> tuple[int, int]:
    """Najwiekszy rozmiar tresci okna (w jednostkach customtkinter)."""
    return (
        int(obszar[2] / skala) - MARGINES_RAMKI_X,
        int(obszar[3] / skala) - MARGINES_RAMKI_Y,
    )


def dopasuj_geometrie(
    szerokosc: int,
    wysokosc: int,
    obszar: tuple[int, int, int, int],
    skala: float,
    pozycja: tuple[int, int] | None = None,
) -> tuple[int, int, int, int]:
    """Przycina rozmiar do obszaru roboczego i wylicza pozycje: wysrodkowana
    albo `pozycja` dosunieta tak, by cale okno bylo na ekranie. Rozmiar jest w
    jednostkach customtkinter, pozycja w pikselach (tak czyta je `geometry`)."""
    maks_szer, maks_wys = maksymalny_rozmiar(obszar, skala)
    szerokosc, wysokosc = min(szerokosc, maks_szer), min(wysokosc, maks_wys)
    lewo, gora, obszar_szer, obszar_wys = obszar
    wolne_x = max(0, obszar_szer - round((szerokosc + MARGINES_RAMKI_X) * skala))
    wolne_y = max(0, obszar_wys - round((wysokosc + MARGINES_RAMKI_Y) * skala))
    if pozycja is None:
        x, y = lewo + wolne_x // 2, gora + wolne_y // 2
    else:
        x = min(max(pozycja[0], lewo), lewo + wolne_x)
        y = min(max(pozycja[1], gora), gora + wolne_y)
    return szerokosc, wysokosc, x, y


class DopasowaneDoEkranu:
    """Domieszka dla ctk.CTk / ctk.CTkToplevel (musi stac PRZED nimi na liscie
    klas bazowych): kazde `geometry("WxH")` i `minsize()` miesci sie w obszarze
    roboczym."""

    def geometry(self, geometry_string: str | None = None):
        if geometry_string is None:
            return super().geometry()
        szer, wys, x, y = self._parse_geometry_string(geometry_string)
        if szer is None:
            return super().geometry(geometry_string)
        pozycja = None if x is None else (x, y)
        obszar = obszar_roboczy(self, pozycja)
        szer, wys, x, y = dopasuj_geometrie(
            szer, wys, obszar, self._get_window_scaling(), pozycja
        )
        return super().geometry(f"{szer}x{wys}+{x}+{y}")

    def minsize(self, width: int, height: int):
        maks_szer, maks_wys = maksymalny_rozmiar(
            obszar_roboczy(self), self._get_window_scaling()
        )
        return super().minsize(min(width, maks_szer), min(height, maks_wys))


def zmaksymalizuj(okno) -> None:
    """Okno na caly obszar roboczy (pasek zadan zostaje widoczny). Dopiero przez
    after(): customtkinter przy starcie mainloop chowa i pokazuje okno, co
    cofa stan "zoomed" ustawiony w __init__."""
    if sys.platform.startswith("win"):
        okno.after(0, lambda: okno.state("zoomed"))


def ekran_na_caly_pulpit(
    okno, szerokosc: int, wysokosc: int, pelna_wysokosc: bool = False
) -> ctk.CTkFrame:
    """Uklad ekranow startowych: zmaksymalizowane okno z wysrodkowana kolumna
    na tresc o dawnym rozmiarze okna (bez rozciagania pol na caly monitor).
    `pelna_wysokosc` - kolumna siega od gory do dolu (listy i kreator).
    Po przywroceniu z maksymalizacji okno ma znow `szerokosc`x`wysokosc`."""
    okno.geometry(f"{szerokosc}x{wysokosc}")
    okno.minsize(szerokosc, wysokosc)
    kolumna = ctk.CTkFrame(okno, width=szerokosc, height=wysokosc, fg_color="transparent")
    kolumna.pack_propagate(False)
    if pelna_wysokosc:
        kolumna.place(relx=0.5, rely=0, anchor="n", relheight=1)
    else:
        kolumna.place(relx=0.5, rely=0.5, anchor="center")
    zmaksymalizuj(okno)
    return kolumna


class PrzewijanaTresc(ctk.CTkScrollableFrame):
    """Przewijana tresc, ktora na duzym ekranie wypelnia cala wysokosc (wiersze
    z `weight` rozciagaja sie jak bez przewijania), a na malym zachowuje swoja
    naturalna wysokosc i przewija sie, zamiast zgniatac tabele do zera."""

    _OKRES_MS = 150

    def __init__(self, master, **kwargs):
        kwargs.setdefault("fg_color", "transparent")
        super().__init__(master, **kwargs)
        self._zadanie_dopasowania = None
        self._parent_canvas.bind("<Configure>", lambda _z: self.dopasuj_wysokosc(), add="+")
        self._pilnuj()

    def dopasuj_wysokosc(self) -> None:
        wysokosc = max(self.winfo_reqheight(), self._parent_canvas.winfo_height())
        if int(float(self._parent_canvas.itemcget(self._create_window_id, "height"))) != wysokosc:
            self._parent_canvas.itemconfigure(self._create_window_id, height=wysokosc)

    def _pilnuj(self) -> None:
        # Raz ustawiona wysokosc wylacza <Configure> przy zmianie tresci
        # (dane doczytywane w tle), stad okresowe sprawdzenie.
        self.dopasuj_wysokosc()
        self._zadanie_dopasowania = self.after(self._OKRES_MS, self._pilnuj)

    def _zagniezdzone_przewijanie(self, widget) -> tk.Canvas | None:
        """Canvas przewijanej ramki (np. tabeli) wewnatrz tej tresci, nad ktora
        jest `widget` - takze nad jej paskiem przewijania i obramowaniem."""
        znaleziony = None
        while widget is not None and widget is not self:
            for dziecko in getattr(widget, "children", {}).values():
                if isinstance(dziecko, tk.Canvas) and any(
                    isinstance(w, ctk.CTkScrollableFrame) for w in dziecko.children.values()
                ):
                    znaleziony = dziecko
            widget = getattr(widget, "master", None)
        return znaleziony if widget is self else None

    def _mouse_wheel_all(self, event):
        # customtkinter nie oddaje kolka rodzicowi: nad tabela, ktora nie ma
        # juz czego przewijac, przewijamy cala tresc.
        wewnetrzny = self._zagniezdzone_przewijanie(event.widget)
        if wewnetrzny is None:
            super()._mouse_wheel_all(event)
            return
        gora, dol = wewnetrzny.yview()
        w_gore = event.delta > 0 or event.num == 4
        if (gora > 0.0) if w_gore else (dol < 1.0):
            sciezka, canvas = str(event.widget), str(wewnetrzny)
            if sciezka != canvas and not sciezka.startswith(canvas + "."):
                self._przewin_z_ramki(wewnetrzny, event)
            return  # nad komorkami tabela przewija sie sama
        zdarzenie = copy.copy(event)
        zdarzenie.widget = self._parent_canvas
        super()._mouse_wheel_all(zdarzenie)

    def _przewin_z_ramki(self, canvas: tk.Canvas, event) -> None:
        """Nad ramka tabeli customtkinter nie przewija wcale, a nad jej paskiem
        tylko o delta/40 - wyrownujemy do kroku jak nad komorkami (delta/6)."""
        if not sys.platform.startswith("win"):
            return
        kroki = -int(event.delta / 6)
        widget = event.widget
        while widget is not None and widget is not self:
            if isinstance(widget, ctk.CTkScrollbar):
                kroki += int(event.delta / 40)  # tyle pasek przewinal juz sam
                break
            widget = widget.master
        canvas.yview("scroll", kroki, "units")

    def destroy(self):
        if self._zadanie_dopasowania is not None:
            self.after_cancel(self._zadanie_dopasowania)
            self._zadanie_dopasowania = None
        super().destroy()


def uklad_szczegolow(okno) -> tuple[PrzewijanaTresc, ctk.CTkFrame]:
    """Uklad okna szczegolow: (przewijana tresc, staly pasek akcji na dole)."""
    okno.grid_columnconfigure(0, weight=1)
    okno.grid_rowconfigure(0, weight=1)
    tresc = PrzewijanaTresc(okno)
    tresc.grid(row=0, column=0, sticky="nsew")
    tresc.grid_columnconfigure(0, weight=1)
    stopka = ctk.CTkFrame(okno, fg_color="transparent", height=0)
    stopka.grid(row=1, column=0, sticky="ew")
    stopka.grid_columnconfigure(0, weight=1)
    return tresc, stopka


def zawijaj_pasek(pasek: ctk.CTkFrame) -> None:
    """Uklada przyciski spakowane w `pasek` w tyle wierszy, ile trzeba, zeby
    zaden nie wystawal poza okno. Wolac po spakowaniu wszystkich."""
    lewe, prawe = [], []
    for widget in pasek.pack_slaves():
        (prawe if widget.pack_info()["side"] == "right" else lewe).append(widget)
    widgety = lewe + prawe[::-1]
    for widget in widgety:
        widget.pack_forget()
    odstep = 8

    def uloz(_zdarzenie=None) -> None:
        skala = pasek._get_widget_scaling()
        dostepne = pasek.winfo_width() / skala
        if dostepne <= 1:
            return
        x = y = wysokosc_wiersza = 0
        for widget in widgety:
            szer = widget.winfo_reqwidth() / skala
            if x and x + szer > dostepne:
                x, y, wysokosc_wiersza = 0, y + wysokosc_wiersza + odstep, 0
            widget.place(x=x, y=y)
            x += szer + odstep
            wysokosc_wiersza = max(wysokosc_wiersza, widget.winfo_reqheight() / skala)
        wysokosc = round(y + wysokosc_wiersza)
        if pasek.cget("height") != wysokosc:
            pasek.configure(height=wysokosc)

    pasek.bind("<Configure>", uloz, add="+")
    pasek.after_idle(uloz)


def zawijaj_naglowek(pasek: ctk.CTkFrame) -> None:
    """Naglowek listy w jednym wierszu `grid`: gdy sie nie miesci, kontrolki
    ukladaja sie w kolejnych wierszach zamiast nachodzic na tytul. Etykieta
    filtra zostaje razem ze swoim polem. Wolac po ulozeniu wszystkich."""
    widgety = sorted(pasek.grid_slaves(row=0), key=lambda w: int(w.grid_info()["column"]))
    grupy: list[list] = []
    for numer, widget in enumerate(widgety):
        poprzedni = widgety[numer - 1] if numer else None
        if numer > 1 and isinstance(poprzedni, ctk.CTkLabel):
            grupy[-1].append(widget)
        else:
            grupy.append([widget])
    odstep = 8

    def szerokosc(widget, skala: float) -> float:
        return widget.winfo_reqwidth() / skala

    def uloz(_zdarzenie=None) -> None:
        skala = pasek._get_widget_scaling()
        dostepne = pasek.winfo_width() / skala
        if dostepne <= 1:
            return
        potrzebne = sum(szerokosc(w, skala) + odstep for w in widgety) + odstep
        if potrzebne <= dostepne:
            if not widgety[0].winfo_manager() == "grid":
                for widget in widgety:
                    widget.place_forget()
                    widget.grid()
            return
        for widget in widgety:
            if widget.winfo_manager() == "grid":
                widget.grid_remove()
        x = y = wysokosc_wiersza = 0
        for grupa in grupy:
            szer = sum(szerokosc(w, skala) + odstep for w in grupa) - odstep
            if x and x + szer > dostepne:
                x, y, wysokosc_wiersza = 0, y + wysokosc_wiersza + odstep, 0
            for widget in grupa:
                widget.place(x=x, y=y)
                x += szerokosc(widget, skala) + odstep
                wysokosc_wiersza = max(wysokosc_wiersza, widget.winfo_reqheight() / skala)
        wysokosc = round(y + wysokosc_wiersza)
        if pasek.cget("height") != wysokosc:
            pasek.configure(height=wysokosc)

    pasek.bind("<Configure>", uloz, add="+")
    pasek.after_idle(uloz)
