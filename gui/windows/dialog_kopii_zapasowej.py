"""Dialogi wykonania i przywracania kopii zapasowej (Faza 22, Etap 4).

Haslo szyfrowania NIGDY nie jest zapamietywane (patrz gui/kopia_zapasowa.py) -
oba dialogi zawsze proszaja o nie na nowo. Przywracanie jest operacja
NIEODWRACALNA (nadpisuje CALA biezaca baze danych), wiec ma dwa niezalezne
potwierdzenia: jawny komunikat ostrzegawczy PRZED wpisaniem hasla, i wymuszone
zamkniecie calej aplikacji PO powodzeniu (stan appki w pamieci jest niespojny
z nowa zawartoscia bazy - bezpieczniej zaczac od czystego startu niz probowac
"na zywo" odswiezyc kazde otwarte okno)."""
import os
from pathlib import Path
from tkinter import filedialog
from tkinter.font import Font
from typing import Callable

import customtkinter as ctk

from app import profil
from gui import kopia_zapasowa as kz
from gui import kopia_zapasowa_haslo as kz_haslo
from gui import profile_rejestr, styl
from gui.api_client import ApiError
from gui.watki import uruchom_w_tle
from gui.geometria import PrzewijanaTresc
from gui.widgets_pomocnicze import (
    Banner,
    komunikat_bledu,
    pokaz_alert,
    potwierdz,
    skroc_sciezke,
    ustaw_tekst_ladowania,
)
from gui.windows.baza_formularza import OknoFormularza

DLUGOSC_MIN_HASLA = 8
# Miejsce na komunikat o bledzie nad formularzem.
_ZAPAS_NA_BANNER = 56


def _uklad(okno, szerokosc: int, tekst_przycisku: str, komenda):
    """Stopka (komunikat i przycisk) zawsze na ekranie, reszta przewijana, gdy
    okno nie miesci sie w obszarze roboczym (duze skalowanie Windows)."""
    stopka = ctk.CTkFrame(okno, fg_color="transparent")
    stopka.pack(side="bottom", fill="x", padx=styl.ODSTEP_DUZY, pady=(styl.ODSTEP_MALY, styl.ODSTEP_DUZY))
    przycisk = ctk.CTkButton(
        stopka, text=tekst_przycisku, fg_color=styl.KOLOR_AKCENT,
        hover_color=styl.KOLOR_AKCENT_HOVER, command=komenda,
    )
    przycisk.pack(side="bottom", fill="x")
    banner = Banner(stopka, wraplength=szerokosc - 4 * styl.ODSTEP_DUZY)
    banner.ustaw_geometrie(
        lambda: banner.pack(fill="x", pady=(0, styl.ODSTEP_MALY), before=przycisk)
    )
    tresc = PrzewijanaTresc(okno)
    tresc.pack(fill="both", expand=True, padx=(styl.ODSTEP_DUZY, styl.ODSTEP_MALY), pady=(styl.ODSTEP_SREDNI, 0))
    return tresc, stopka, banner, przycisk


def _skroc_w_srodku(tekst: str, font: Font, szerokosc: int) -> str:
    """Wielokropek w srodku - w nazwie kopii wazny jest poczatek, data i
    rozszerzenie."""
    if font.measure(tekst) <= szerokosc:
        return tekst
    for znaki in range(len(tekst) - 1, 1, -1):
        koniec = (znaki + 1) // 2
        skrocony = f"{tekst[:znaki - koniec]}…{tekst[-koniec:]}"
        if font.measure(skrocony) <= szerokosc:
            return skrocony
    return "…"


def _dopasuj_wysokosc(okno, tresc, stopka, szerokosc: int, wysokosc: int) -> None:
    """Dluga sciezka katalogu zawija sie w wiele wierszy - okno rosnie razem z
    trescia (do wysokosci ekranu)."""
    okno.update_idletasks()
    piksele = tresc.winfo_reqheight() + stopka.winfo_reqheight()
    potrzebne = (
        round(piksele / stopka._get_widget_scaling())
        + styl.ODSTEP_SREDNI + styl.ODSTEP_MALY + styl.ODSTEP_DUZY + _ZAPAS_NA_BANNER
    )
    okno.geometry(f"{szerokosc}x{max(wysokosc, potrzebne)}")


class DialogWykonajBackup(OknoFormularza):
    def __init__(self, master, katalog_docelowy: str, on_wykonano: Callable[[], None]):
        super().__init__(master)
        self.title("Wykonaj kopię zapasową")
        self.geometry("520x380")
        self.resizable(False, False)

        self._katalog_docelowy = katalog_docelowy
        self._on_wykonano = on_wykonano

        self._tresc, stopka, self._banner, self._przycisk = _uklad(
            self, 520, "Wykonaj kopię zapasową", self._wykonaj
        )
        kontener = self._tresc

        ctk.CTkLabel(
            kontener,
            text=(
                f"Kopia zostanie zapisana w:\n{skroc_sciezke(katalog_docelowy)}\n\n"
                "Ustaw hasło szyfrowania kopii - INNE niż hasło logowania do "
                "aplikacji. Zapamiętaj je lub zapisz w bezpiecznym miejscu: "
                "appka NIGDZIE go nie zapisuje, więc bez niego przywrócenie "
                "tej kopii nie będzie możliwe."
            ),
            font=styl.CZCIONKA_TRESC,
            text_color=styl.KOLOR_TEKST_GLOWNY,
            wraplength=440,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_SREDNI))

        ctk.CTkLabel(
            kontener, text="Hasło szyfrowania *", font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        self._pole_haslo = ctk.CTkEntry(kontener, show="•", font=styl.CZCIONKA_TRESC)
        self._pole_haslo.pack(fill="x", pady=(0, styl.ODSTEP_MALY))

        ctk.CTkLabel(
            kontener, text="Powtórz hasło *", font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        self._pole_haslo2 = ctk.CTkEntry(kontener, show="•", font=styl.CZCIONKA_TRESC)
        self._pole_haslo2.pack(fill="x", pady=(0, styl.ODSTEP_SREDNI))

        self.ustaw_akcje_zapisu(self._wykonaj, self._przycisk)
        self.zapamietaj_stan_poczatkowy()
        _dopasuj_wysokosc(self, kontener, stopka, 520, 380)

    def _wykonaj(self) -> None:
        haslo = self._pole_haslo.get()
        haslo2 = self._pole_haslo2.get()
        if len(haslo) < DLUGOSC_MIN_HASLA:
            self._banner.pokaz(f"Hasło szyfrowania musi mieć co najmniej {DLUGOSC_MIN_HASLA} znaków.")
            return
        if haslo != haslo2:
            self._banner.pokaz("Hasła nie są identyczne.")
            return
        self._banner.ukryj()

        ustaw_tekst_ladowania(
            self._przycisk, True, "Wykonaj kopię zapasową", "Wykonywanie kopii zapasowej..."
        )

        def zadanie():
            try:
                return kz.wykonaj_backup(Path(self._katalog_docelowy), haslo)
            except kz.BladKopiiZapasowej as e:
                raise ApiError(str(e)) from e

        def sukces(plik: Path) -> None:
            master = self.master
            self._on_wykonano()
            self.destroy()
            pokaz_alert(
                master,
                f"Kopia zapisana jako:\n{plik.name}\n\nw katalogu:\n{plik.parent}",
                tytul="Kopia zapasowa wykonana",
                typ="sukces",
            )

        def blad(e: ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk, False, "Wykonaj kopię zapasową")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)


class DialogWlaczAutomatycznyBackup(OknoFormularza):
    """Rozszerzenie Fazy 22 - wlaczenie trybu 'Wykonuj automatycznie'.
    Haslo szyfrowania jest tu jedyny raz PROSZONE i od razu ZAPISYWANE
    (Windows DPAPI, gui/kopia_zapasowa_haslo.py), zeby kolejne automatyczne
    wykonania (gui/windows/glowne_okno.py:_sprawdz_backup) mogly dzialac bez
    pytania. Swiadomy kompromis bezpieczenstwa wobec trybu 'Pytaj mnie za
    kazdym razem' (haslo tam NIGDY nie jest zapisywane) - wyjasniony wprost
    w tresci ponizej, nie ukryty. Po zapisaniu hasla od razu wykonuje
    pierwsza kopie - potwierdza, ze haslo/katalog faktycznie dzialaja,
    zamiast czekac w niepewnosci do nastepnego startu appki."""

    def __init__(
        self,
        master,
        katalog_docelowy: str,
        on_wlaczono: Callable[[], None],
        on_anulowano: Callable[[], None],
    ):
        super().__init__(master)
        self.title("Wykonuj kopie zapasowe automatycznie")
        self.geometry("600x420")
        self.resizable(False, False)

        self._katalog_docelowy = katalog_docelowy
        self._on_wlaczono = on_wlaczono
        self._on_anulowano = on_anulowano
        self._zamkniete_bez_wlaczenia = True

        self._tresc, stopka, self._banner, self._przycisk = _uklad(
            self, 600, "Włącz automatyczne kopie", self._wlacz
        )
        kontener = self._tresc

        ctk.CTkLabel(
            kontener,
            text=(
                f"Kopie będą zapisywane automatycznie w:\n{skroc_sciezke(katalog_docelowy)}\n\n"
                "Ustaw hasło szyfrowania kopii. W tym trybie appka zapisze je "
                "bezpiecznie na tym komputerze (Windows DPAPI), żeby móc "
                "wykonywać kopie bez pytania Cię za każdym razem.\n\n"
                "UWAGA: w odróżnieniu od trybu „Pytaj mnie za każdym razem”, "
                "to hasło jest powiązane z TYM komputerem i kontem Windows - "
                "przy awarii tego komputera będziesz musiał(a) je odtworzyć "
                "z pamięci, żeby odszyfrować kopię gdzie indziej. Warto mimo "
                "to je zapamiętać/zapisać osobno."
            ),
            font=styl.CZCIONKA_TRESC,
            text_color=styl.KOLOR_TEKST_GLOWNY,
            wraplength=520,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_SREDNI))

        ctk.CTkLabel(
            kontener, text="Hasło szyfrowania *", font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        self._pole_haslo = ctk.CTkEntry(kontener, show="•", font=styl.CZCIONKA_TRESC)
        self._pole_haslo.pack(fill="x", pady=(0, styl.ODSTEP_MALY))

        ctk.CTkLabel(
            kontener, text="Powtórz hasło *", font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        self._pole_haslo2 = ctk.CTkEntry(kontener, show="•", font=styl.CZCIONKA_TRESC)
        self._pole_haslo2.pack(fill="x", pady=(0, styl.ODSTEP_SREDNI))

        self.ustaw_akcje_zapisu(self._wlacz, self._przycisk)
        self.zapamietaj_stan_poczatkowy()
        _dopasuj_wysokosc(self, kontener, stopka, 600, 420)

    def destroy(self) -> None:
        # Wolane niezaleznie od sciezki zamkniecia (Esc, X, potwierdzenie
        # niezapisanych zmian z OknoFormularza) - jesli okno znika BEZ
        # przejscia przez sukces() ponizej, przelacznik w Ustawieniach musi
        # wrocic na "Pytaj mnie za kazdym razem" (inaczej pokazywalby tryb
        # automatyczny, ktory nigdy faktycznie nie zostal wlaczony).
        if self._zamkniete_bez_wlaczenia:
            self._on_anulowano()
        super().destroy()

    def _wlacz(self) -> None:
        haslo = self._pole_haslo.get()
        haslo2 = self._pole_haslo2.get()
        if len(haslo) < DLUGOSC_MIN_HASLA:
            self._banner.pokaz(f"Hasło szyfrowania musi mieć co najmniej {DLUGOSC_MIN_HASLA} znaków.")
            return
        if haslo != haslo2:
            self._banner.pokaz("Hasła nie są identyczne.")
            return
        self._banner.ukryj()

        ustaw_tekst_ladowania(
            self._przycisk, True, "Włącz automatyczne kopie", "Wykonywanie pierwszej kopii..."
        )

        def zadanie():
            try:
                plik = kz.wykonaj_backup(Path(self._katalog_docelowy), haslo)
            except kz.BladKopiiZapasowej as e:
                raise ApiError(str(e)) from e
            kz_haslo.zapisz_haslo(haslo)
            kz.ustaw_tryb_backupu(kz.TRYB_AUTOMATYCZNY)
            return plik

        def sukces(plik: Path) -> None:
            self._zamkniete_bez_wlaczenia = False
            self._on_wlaczono()
            self.destroy()
            pokaz_alert(
                self.master,
                f"Pierwsza kopia zapisana jako:\n{plik.name}\n\n"
                "Kolejne appka wykona sama, gdy minie 7 dni od poprzedniej.",
                tytul="Automatyczne kopie włączone",
                typ="sukces",
            )

        def blad(e: ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk, False, "Włącz automatyczne kopie")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)


class DialogPrzywrocBackup(OknoFormularza):
    def __init__(self, master):
        super().__init__(master)
        self.title("Przywróć z kopii zapasowej")
        self.geometry("460x420")
        self.resizable(False, False)

        self._plik: Path | None = None

        self._tresc, stopka, self._banner, self._przycisk = _uklad(
            self, 460, "Przywróć (nadpisze bieżące dane)", self._przywroc
        )
        self._przycisk.configure(
            fg_color=styl.KOLOR_BLAD_PRZYCISK, hover_color=styl.KOLOR_BLAD_PRZYCISK
        )
        kontener = self._tresc

        ostrzezenie = ctk.CTkFrame(
            kontener, fg_color=styl.KOLOR_BLAD_TLO, corner_radius=styl.PROMIEN_NAROZNIKA
        )
        ostrzezenie.pack(fill="x", pady=(0, styl.ODSTEP_SREDNI))
        ctk.CTkLabel(
            ostrzezenie,
            text=(
                "UWAGA: przywrócenie NADPISZE CAŁKOWICIE bieżące dane (wszystkie "
                "faktury, klientów, magazyn) danymi z wybranej kopii zapasowej. "
                "Tej operacji nie można cofnąć. Po zakończeniu aplikacja zostanie "
                "zamknięta - uruchom ją ponownie."
            ),
            font=styl.CZCIONKA_TRESC_POGRUBIONA,
            text_color=styl.KOLOR_BLAD,
            wraplength=360,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=styl.ODSTEP_SREDNI, pady=styl.ODSTEP_SREDNI)

        ctk.CTkLabel(
            kontener, text="Plik kopii zapasowej *", font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        wiersz_pliku = ctk.CTkFrame(kontener, fg_color="transparent")
        wiersz_pliku.pack(fill="x", pady=(0, styl.ODSTEP_MALY))
        wiersz_pliku.grid_columnconfigure(0, weight=1)
        self._etykieta_plik = ctk.CTkLabel(
            wiersz_pliku, text="Nie wybrano", font=styl.CZCIONKA_TRESC,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        )
        self._etykieta_plik.grid(row=0, column=0, sticky="ew", padx=(0, styl.ODSTEP_MALY))
        self._etykieta_plik.bind("<Configure>", lambda _z: self._pokaz_nazwe_pliku(), add="+")
        ctk.CTkButton(
            wiersz_pliku, text="Wybierz...", font=styl.CZCIONKA_DROBNA, width=90,
            fg_color="transparent", border_width=1, border_color=styl.KOLOR_OBRAMOWANIE,
            text_color=styl.KOLOR_TEKST_GLOWNY, hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
            command=self._wybierz_plik,
        ).grid(row=0, column=1)

        ctk.CTkLabel(
            kontener, text="Hasło szyfrowania kopii *", font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        self._pole_haslo = ctk.CTkEntry(kontener, show="•", font=styl.CZCIONKA_TRESC)
        self._pole_haslo.pack(fill="x", pady=(0, styl.ODSTEP_SREDNI))

        self.zapamietaj_stan_poczatkowy()
        _dopasuj_wysokosc(self, kontener, stopka, 460, 420)

    def _wybierz_plik(self) -> None:
        sciezka = filedialog.askopenfilename(
            parent=self,
            title="Wybierz plik kopii zapasowej",
            filetypes=[("Kopia zapasowa Faktury Pro", "*.fpbk"), ("Wszystkie pliki", "*.*")],
        )
        if not sciezka:
            return
        self._plik = Path(sciezka)
        self._etykieta_plik.configure(text_color=styl.KOLOR_TEKST_GLOWNY)
        self._pokaz_nazwe_pliku()

    def _pokaz_nazwe_pliku(self) -> None:
        if self._plik is None:
            return
        etykieta = self._etykieta_plik
        font = Font(font=etykieta._label.cget("font"))
        # Zapas na wewnetrzne marginesy tk.Label.
        tekst = _skroc_w_srodku(self._plik.name, font, etykieta.winfo_width() - 8)
        if tekst != etykieta.cget("text"):
            etykieta.configure(text=tekst)

    def _przywroc(self) -> None:
        if self._plik is None:
            self._banner.pokaz("Wybierz plik kopii zapasowej.")
            return
        haslo = self._pole_haslo.get()
        if not haslo:
            self._banner.pokaz("Podaj hasło szyfrowania kopii zapasowej.")
            return
        self._banner.ukryj()

        # Zanim appka cokolwiek nadpisze, podglada manifest kopii (Faza 25) -
        # zeby ostrzec, jesli backup nalezy do INNEJ firmy niz aktywny profil
        # (np. przez pomylke wybrano plik firmy A, majac otwarta firme B).
        # Ten sam zestaw wyjatkow (zle haslo/uszkodzony plik) co przy
        # docelowym przywroceniu ponizej - jesli podglad sie nie uda, samo
        # przywrocenie i tak by sie nie udalo, wiec pokazujemy blad od razu.
        ustaw_tekst_ladowania(
            self._przycisk, True, "Przywróć (nadpisze bieżące dane)", "Sprawdzanie kopii zapasowej..."
        )

        def zadanie_podgladu():
            try:
                return kz.podejrzyj_manifest(self._plik, haslo)
            except kz.NieprawidloweHaslo as e:
                raise ApiError(str(e)) from e
            except kz.BladKopiiZapasowej as e:
                raise ApiError(str(e)) from e

        def po_podgladzie(manifest: dict) -> None:
            ustaw_tekst_ladowania(self._przycisk, False, "Przywróć (nadpisze bieżące dane)")
            if not self._potwierdz_przywrocenie(manifest):
                return
            self._wykonaj_przywrocenie(haslo)

        def blad_podgladu(e: ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk, False, "Przywróć (nadpisze bieżące dane)")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie_podgladu, po_podgladzie, blad_podgladu)

    def _potwierdz_przywrocenie(self, manifest: dict) -> bool:
        nazwa_backupu = manifest.get("nazwa_firmy")
        nazwa_aktywna = None
        profil_id = profil.id_profilu_aktywnego()
        if profil_id is not None:
            wpis = profile_rejestr.pobierz(profil_id)
            if wpis is not None:
                nazwa_aktywna = wpis.nazwa_wyswietlana

        if nazwa_backupu and nazwa_aktywna and nazwa_backupu != nazwa_aktywna:
            if not potwierdz(
                self,
                f"Ta kopia zapasowa należy do firmy „{nazwa_backupu}”, a aktywna "
                f"jest teraz firma „{nazwa_aktywna}”.\n\n"
                "Przywrócenie NADPISZE dane aktywnej firmy danymi z INNEJ firmy. "
                "Czy na pewno chcesz kontynuować?",
                tytul="Kopia zapasowa innej firmy",
                niebezpieczne=True,
            ):
                return False

        return potwierdz(
            self,
            "Zamierzasz nadpisać WSZYSTKIE bieżące dane aplikacji zawartością "
            f"kopii zapasowej „{self._plik.name}”. Tej operacji nie można cofnąć.\n\n"
            "Czy na pewno chcesz kontynuować?",
            tytul="Potwierdź przywrócenie danych",
            niebezpieczne=True,
        )

    def _wykonaj_przywrocenie(self, haslo: str) -> None:
        ustaw_tekst_ladowania(
            self._przycisk, True, "Przywróć (nadpisze bieżące dane)", "Przywracanie danych..."
        )

        def zadanie():
            try:
                kz.przywroc_z_backupu(self._plik, haslo)
            except kz.NieprawidloweHaslo as e:
                raise ApiError(str(e)) from e
            except kz.BladKopiiZapasowej as e:
                raise ApiError(str(e)) from e

        def sukces(_wynik) -> None:
            pokaz_alert(
                self,
                "Dane zostały przywrócone z kopii zapasowej.\n\n"
                "Aplikacja zostanie teraz zamknięta - uruchom ją ponownie, "
                "aby zobaczyć przywrócone dane.",
                tytul="Dane przywrócone",
                typ="sukces",
            )
            from gui import proces_aplikacji

            proces_aplikacji.zatrzymaj_wszystko()
            os._exit(0)

        def blad(e: ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk, False, "Przywróć (nadpisze bieżące dane)")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)
