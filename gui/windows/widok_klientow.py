import customtkinter as ctk

from gui import api_client, ikony, nastawienia, styl
from gui.geometria import zawijaj_naglowek
from gui.eksport_csv import eksportuj_do_csv
from gui.watki import uruchom_w_tle
from gui.widgets_pomocnicze import debounce_wyszukiwania, komunikat_bledu, ustaw_tekst_ladowania
from gui.windows.baza_formularza import jedno_okno
from gui.windows.dialog_importu_klientow import DialogImportuKlientow
from gui.windows.formularz_klienta import FormularzKlienta
from gui.windows.tabela import Tabela

KOLUMNY = [
    ("nazwa", "Nazwa", 3),
    ("typ_kontrahenta", "Typ", 1),
    ("nip", "NIP", 1),
    ("miejscowosc", "Miejscowość", 2),
    ("email", "Email", 2),
    ("telefon", "Telefon", 1),
]

# Faza 29 - etykiety roli kontrahenta w tabeli (patrz app/models/enums.py:TypKontrahenta).
_ETYKIETY_TYPU_KONTRAHENTA = {"klient": "Klient", "dostawca": "Dostawca", "oba": "Oba"}

# Faza 26 - eksport pelnego katalogu klientow (nie tylko tego, co akurat jest
# zaladowane/przefiltrowane w tabeli), zeby "dane nie byly uwiezione w appce"
# faktycznie obejmowalo WSZYSTKICH klientow, aktywnych i nieaktywnych.
KOLUMNY_CSV_KLIENTOW = [
    ("nazwa", "Nazwa"),
    ("typ_kontrahenta", "Typ kontrahenta"),
    ("nip", "NIP"),
    ("ulica", "Ulica"),
    ("kod_pocztowy", "Kod pocztowy"),
    ("miejscowosc", "Miejscowość"),
    ("kraj", "Kraj"),
    ("email", "Email"),
    ("telefon", "Telefon"),
    ("domyslna_waluta", "Domyślna waluta"),
    ("domyslny_termin_platnosci_dni", "Termin płatności (dni)"),
    ("aktywny", "Aktywny"),
]

_KLUCZ_SORTOWANIE = "sortowanie_klienci"

# Mirror LIMIT_STRONY_FAKTUR w gui/windows/widok_faktur.py - patrz tam po
# uzasadnienie "Zaladuj wiecej" zamiast pobierania wszystkiego naraz.
LIMIT_STRONY_KLIENTOW = 200


class WidokKlientow(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master, fg_color=styl.KOLOR_TLO)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._klienci: list[dict] = []
        self._ma_wiecej_klientow = False

        pasek_naglowka = ctk.CTkFrame(self, fg_color="transparent")
        pasek_naglowka.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=styl.ODSTEP_DUZY,
            pady=(styl.ODSTEP_DUZY, styl.ODSTEP_SREDNI),
        )
        pasek_naglowka.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            pasek_naglowka,
            text="Klienci",
            font=styl.NAGLOWEK_1,
            text_color=styl.KOLOR_TEKST_GLOWNY,
        ).grid(row=0, column=0, sticky="w")

        self._pole_szukaj = ctk.CTkEntry(
            pasek_naglowka,
            font=styl.CZCIONKA_TRESC,
            width=220,
            placeholder_text="Szukaj po nazwie...",
        )
        self._pole_szukaj.grid(row=0, column=1, padx=(0, styl.ODSTEP_SREDNI))
        # Debounce (250ms) - bez tego kazde nacisniecie klawisza przebudowywalo
        # cala tabele (do 200 wierszy) od zera, patrz diagnoza w CLAUDE.md.
        self._pole_szukaj.bind(
            "<KeyRelease>", debounce_wyszukiwania(self, self._odswiez_tabele)
        )

        self._przycisk_eksportuj = ctk.CTkButton(
            pasek_naglowka,
            text="Eksportuj do CSV",
            font=styl.CZCIONKA_TRESC,
            fg_color="transparent",
            border_width=1,
            border_color=styl.KOLOR_OBRAMOWANIE,
            text_color=styl.KOLOR_TEKST_GLOWNY,
            hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
            command=self._eksportuj_csv,
        )
        self._przycisk_eksportuj.grid(row=0, column=2, padx=(0, styl.ODSTEP_MALY))

        ctk.CTkButton(
            pasek_naglowka,
            text="Importuj z CSV",
            font=styl.CZCIONKA_TRESC,
            fg_color="transparent",
            border_width=1,
            border_color=styl.KOLOR_OBRAMOWANIE,
            text_color=styl.KOLOR_TEKST_GLOWNY,
            hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
            command=self._otworz_import_csv,
        ).grid(row=0, column=3, padx=(0, styl.ODSTEP_MALY))

        ctk.CTkButton(
            pasek_naglowka,
            text="Dodaj klienta",
            image=ikony.ikona_stala("plus"),
            compound="left",
            font=styl.CZCIONKA_TRESC,
            fg_color=styl.KOLOR_AKCENT,
            hover_color=styl.KOLOR_AKCENT_HOVER,
            command=self._otworz_formularz,
        ).grid(row=0, column=4)
        zawijaj_naglowek(pasek_naglowka)

        sortowanie_zapisane = nastawienia.wczytaj(_KLUCZ_SORTOWANIE)
        sortowanie_poczatkowe = (
            tuple(sortowanie_zapisane) if isinstance(sortowanie_zapisane, list) else None
        )
        self._tabela = Tabela(
            self,
            kolumny=KOLUMNY, kolumna_skracana="nazwa",
            on_wiersz_kliknij=self._otworz_edycji,
            sortowalne=True,
            sortowanie_poczatkowe=sortowanie_poczatkowe,
            on_zmiana_sortowania=lambda klucz, malejaco: nastawienia.zapisz(
                _KLUCZ_SORTOWANIE, [klucz, malejaco]
            ),
        )
        self._tabela.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=styl.ODSTEP_DUZY,
            pady=(0, styl.ODSTEP_DUZY),
        )

        self._przycisk_wiecej = ctk.CTkButton(
            self,
            text="Załaduj więcej klientów",
            font=styl.CZCIONKA_TRESC,
            fg_color="transparent",
            border_width=1,
            border_color=styl.KOLOR_OBRAMOWANIE,
            text_color=styl.KOLOR_TEKST_GLOWNY,
            hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
            command=self._zaladuj_wiecej,
        )
        # Gridowany dopiero w _zaktualizuj_przycisk_wiecej() - patrz tam.

    def fokus_wyszukiwania(self) -> None:
        self._pole_szukaj.focus_set()

    def odswiez(self) -> None:
        def zadanie():
            return api_client.pobierz_klientow(
                tylko_aktywni=True, skip=0, limit=LIMIT_STRONY_KLIENTOW
            )

        def sukces(klienci: list[dict]) -> None:
            self._klienci = klienci
            self._ma_wiecej_klientow = len(klienci) == LIMIT_STRONY_KLIENTOW
            self._odswiez_tabele()
            self._zaktualizuj_przycisk_wiecej()

        def blad(e: api_client.ApiError) -> None:
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad, wskaznik=self._tabela)

    def _zaktualizuj_przycisk_wiecej(self) -> None:
        if self._ma_wiecej_klientow:
            self._przycisk_wiecej.grid(row=2, column=0, pady=(0, styl.ODSTEP_DUZY))
        else:
            self._przycisk_wiecej.grid_remove()

    def _zaladuj_wiecej(self) -> None:
        skip = len(self._klienci)

        def zadanie():
            return api_client.pobierz_klientow(
                tylko_aktywni=True, skip=skip, limit=LIMIT_STRONY_KLIENTOW
            )

        def sukces(strona: list[dict]) -> None:
            self._klienci = self._klienci + strona
            self._ma_wiecej_klientow = len(strona) == LIMIT_STRONY_KLIENTOW
            self._odswiez_tabele()
            self._zaktualizuj_przycisk_wiecej()
            ustaw_tekst_ladowania(self._przycisk_wiecej, False, "Załaduj więcej klientów")

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_wiecej, False, "Załaduj więcej klientów")
            komunikat_bledu(self, e.komunikat)

        ustaw_tekst_ladowania(self._przycisk_wiecej, True, "Załaduj więcej klientów", "Ładowanie...")
        uruchom_w_tle(self, zadanie, sukces, blad)

    def _odswiez_tabele(self) -> None:
        szukana_fraza = self._pole_szukaj.get().strip().lower()
        if szukana_fraza:
            klienci = [k for k in self._klienci if szukana_fraza in k["nazwa"].lower()]
        else:
            klienci = self._klienci
        self._tabela.ustaw_dane(
            klienci,
            formatery={
                "typ_kontrahenta": lambda k: _ETYKIETY_TYPU_KONTRAHENTA.get(
                    k.get("typ_kontrahenta"), "Klient"
                )
            },
        )

    @jedno_okno
    def _otworz_formularz(self) -> None:
        return FormularzKlienta(self, on_zapisano=self.odswiez)

    @jedno_okno
    def _otworz_edycji(self, wiersz: dict) -> None:
        return FormularzKlienta(self, on_zapisano=self.odswiez, klient=wiersz)

    @jedno_okno
    def _otworz_import_csv(self) -> None:
        return DialogImportuKlientow(self, on_zaimportowano=self.odswiez)

    def _eksportuj_csv(self) -> None:
        ustaw_tekst_ladowania(self._przycisk_eksportuj, True, "Eksportuj do CSV", "Wczytywanie...")

        def zadanie():
            return _pobierz_wszystkich_klientow()

        def sukces(klienci: list[dict]) -> None:
            ustaw_tekst_ladowania(self._przycisk_eksportuj, False, "Eksportuj do CSV")
            formatery = {
                "aktywny": lambda k: "Tak" if k["aktywny"] else "Nie",
                "typ_kontrahenta": lambda k: _ETYKIETY_TYPU_KONTRAHENTA.get(
                    k.get("typ_kontrahenta"), "Klient"
                ),
            }
            eksportuj_do_csv(self, klienci, KOLUMNY_CSV_KLIENTOW, "klienci.csv", formatery=formatery)

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_eksportuj, False, "Eksportuj do CSV")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)


def _pobierz_wszystkich_klientow() -> list[dict]:
    """Eksport CSV (Faza 26) ma objac WSZYSTKICH klientow, nie tylko strone
    zaladowana do widoku (GET /klienci ma twardy limit 200 na zapytanie) -
    dopina kolejne strony, dopoki serwer zwraca pelna strone."""
    wszyscy: list[dict] = []
    skip = 0
    while True:
        strona = api_client.pobierz_klientow(tylko_aktywni=False, skip=skip, limit=200)
        wszyscy.extend(strona)
        if len(strona) < 200:
            return wszyscy
        skip += 200
