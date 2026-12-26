import customtkinter as ctk

from gui import api_client, formatowanie, ikony, nastawienia, styl
from gui.watki import uruchom_w_tle
from gui.widgets_pomocnicze import debounce_wyszukiwania, komunikat_bledu, ustaw_tekst_ladowania
from gui.windows.baza_formularza import jedno_okno
from gui.windows.formularz_budowy import FormularzBudowy
from gui.windows.szczegoly_budowy import SzczegolyBudowy
from gui.windows.tabela import Tabela

KOLUMNY = [
    ("nazwa", "Nazwa", 3),
    ("adres", "Adres", 2),
    ("status", "Status", 1),
    ("data_rozpoczecia", "Data rozpoczęcia", 1),
]

_KLUCZ_SORTOWANIE = "sortowanie_budowy"

# Mirror LIMIT_STRONY_KLIENTOW w gui/windows/widok_klientow.py.
LIMIT_STRONY_BUDOW = 200


class WidokBudowy(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master, fg_color=styl.KOLOR_TLO)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._budowy: list[dict] = []
        self._ma_wiecej = False

        pasek_naglowka = ctk.CTkFrame(self, fg_color="transparent")
        pasek_naglowka.grid(
            row=0, column=0, sticky="ew",
            padx=styl.ODSTEP_DUZY, pady=(styl.ODSTEP_DUZY, styl.ODSTEP_SREDNI),
        )
        pasek_naglowka.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            pasek_naglowka, text="Budowy", font=styl.NAGLOWEK_1, text_color=styl.KOLOR_TEKST_GLOWNY,
        ).grid(row=0, column=0, sticky="w")

        self._pole_szukaj = ctk.CTkEntry(
            pasek_naglowka, font=styl.CZCIONKA_TRESC, width=220,
            placeholder_text="Szukaj po nazwie...",
        )
        self._pole_szukaj.grid(row=0, column=1, padx=(0, styl.ODSTEP_SREDNI))
        self._pole_szukaj.bind("<KeyRelease>", debounce_wyszukiwania(self, self.odswiez))

        ctk.CTkButton(
            pasek_naglowka,
            text="Dodaj budowę",
            image=ikony.ikona_stala("plus"),
            compound="left",
            font=styl.CZCIONKA_TRESC,
            fg_color=styl.KOLOR_AKCENT,
            hover_color=styl.KOLOR_AKCENT_HOVER,
            command=self._otworz_formularz,
        ).grid(row=0, column=2)

        sortowanie_zapisane = nastawienia.wczytaj(_KLUCZ_SORTOWANIE)
        sortowanie_poczatkowe = (
            tuple(sortowanie_zapisane) if isinstance(sortowanie_zapisane, list) else None
        )
        self._tabela = Tabela(
            self,
            kolumny=KOLUMNY, kolumna_skracana="nazwa",
            on_wiersz_kliknij=self._otworz_szczegoly,
            sortowalne=True,
            sortowanie_poczatkowe=sortowanie_poczatkowe,
            on_zmiana_sortowania=lambda klucz, malejaco: nastawienia.zapisz(
                _KLUCZ_SORTOWANIE, [klucz, malejaco]
            ),
        )
        self._tabela.grid(row=1, column=0, sticky="nsew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_DUZY))

        self._przycisk_wiecej = ctk.CTkButton(
            self,
            text="Załaduj więcej budów",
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
        fraza = self._pole_szukaj.get().strip() or None

        def zadanie():
            return api_client.pobierz_budowy(
                fraza=fraza, tylko_aktywne=False, skip=0, limit=LIMIT_STRONY_BUDOW
            )

        def sukces(budowy: list[dict]) -> None:
            self._budowy = budowy
            self._ma_wiecej = len(budowy) == LIMIT_STRONY_BUDOW
            self._odswiez_tabele()
            self._zaktualizuj_przycisk_wiecej()

        def blad(e: api_client.ApiError) -> None:
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad, wskaznik=self._tabela)

    def _zaktualizuj_przycisk_wiecej(self) -> None:
        if self._ma_wiecej:
            self._przycisk_wiecej.grid(row=2, column=0, pady=(0, styl.ODSTEP_DUZY))
        else:
            self._przycisk_wiecej.grid_remove()

    def _zaladuj_wiecej(self) -> None:
        fraza = self._pole_szukaj.get().strip() or None
        skip = len(self._budowy)

        def zadanie():
            return api_client.pobierz_budowy(
                fraza=fraza, tylko_aktywne=False, skip=skip, limit=LIMIT_STRONY_BUDOW
            )

        def sukces(strona: list[dict]) -> None:
            self._budowy = self._budowy + strona
            self._ma_wiecej = len(strona) == LIMIT_STRONY_BUDOW
            self._odswiez_tabele()
            self._zaktualizuj_przycisk_wiecej()
            ustaw_tekst_ladowania(self._przycisk_wiecej, False, "Załaduj więcej budów")

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_wiecej, False, "Załaduj więcej budów")
            komunikat_bledu(self, e.komunikat)

        ustaw_tekst_ladowania(self._przycisk_wiecej, True, "Załaduj więcej budów", "Ładowanie...")
        uruchom_w_tle(self, zadanie, sukces, blad)

    def _odswiez_tabele(self) -> None:
        self._tabela.ustaw_dane(
            self._budowy,
            formatery={
                "status": lambda b: formatowanie.formatuj_status_budowy(b["status"]),
                "adres": lambda b: b.get("adres") or "—",
                "data_rozpoczecia": lambda b: formatowanie.formatuj_date(b.get("data_rozpoczecia")),
            },
        )

    @jedno_okno
    def _otworz_formularz(self) -> None:
        return FormularzBudowy(self, on_zapisano=lambda _b: self.odswiez())

    @jedno_okno
    def _otworz_szczegoly(self, wiersz: dict) -> None:
        return SzczegolyBudowy(self, budowa_id=wiersz["id"], on_zmiana=self.odswiez)
