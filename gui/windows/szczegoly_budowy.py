from typing import Callable

import customtkinter as ctk

from gui import api_client, formatowanie, styl
from gui.watki import uruchom_w_tle
from gui.widgets_pomocnicze import komunikat_bledu
from gui.windows.baza_formularza import OknoDialogu
from gui.windows.formularz_budowy import FormularzBudowy
from gui.windows.szczegoly_dokumentu_magazynowego import SzczegolyDokumentuMagazynowego
from gui.windows.szczegoly_oferty import SzczegolyOferty
from gui.windows.tabela import Tabela

KOLUMNY_DOKUMENTOW = [
    ("typ", "Typ", 1),
    ("numer", "Numer", 2),
    ("data_dokumentu", "Data", 2),
    ("wartosc_grosze", "Wartość (szacunkowa)", 2),
]

KOLUMNY_OFERT = [
    ("numer", "Numer", 2),
    ("klient_nazwa", "Klient", 3),
    ("data_wystawienia", "Data", 2),
    ("status", "Status", 2),
    ("suma_brutto_grosze", "Kwota", 2),
]


class SzczegolyBudowy(OknoDialogu):
    """Szczegoly budowy (Faza 31) - w odroznieniu od Klienta (gdzie klik na
    liscie od razu otwiera formularz edycji), Budowa dostaje wlasny widok
    tylko-do-odczytu z powiazanymi dokumentami i sumami - to glowny cel tej
    funkcjonalnosci (wglad biznesowy w koszt/przychod danej budowy)."""

    def __init__(self, master, budowa_id: int, on_zmiana: Callable[[], None] | None = None):
        super().__init__(master)
        self.title("Szczegóły budowy")
        self.geometry("760x680")

        self._budowa_id = budowa_id
        self._on_zmiana = on_zmiana or (lambda: None)
        self._podsumowanie: dict | None = None

        self._etykieta_ladowania = ctk.CTkLabel(
            self, text="Ładowanie...", font=styl.CZCIONKA_TRESC, text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
        )
        self._etykieta_ladowania.pack(expand=True)

        self._zaladuj()

    def _zaladuj(self) -> None:
        def zadanie():
            return api_client.pobierz_podsumowanie_budowy(self._budowa_id)

        def sukces(podsumowanie: dict) -> None:
            self._podsumowanie = podsumowanie
            for dziecko in self.winfo_children():
                dziecko.destroy()
            self._zbuduj_widok(podsumowanie)

        def blad(e: api_client.ApiError) -> None:
            komunikat_bledu(self, e.komunikat)
            self.destroy()

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _zbuduj_widok(self, podsumowanie: dict) -> None:
        budowa = podsumowanie["budowa"]
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)
        self.grid_rowconfigure(6, weight=1)

        naglowek = ctk.CTkFrame(self, fg_color=styl.KOLOR_KARTA, corner_radius=styl.PROMIEN_NAROZNIKA)
        naglowek.grid(row=0, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=styl.ODSTEP_DUZY)

        wiersz_tytulu = ctk.CTkFrame(naglowek, fg_color="transparent")
        wiersz_tytulu.pack(fill="x", padx=styl.ODSTEP_SREDNI, pady=(styl.ODSTEP_SREDNI, styl.ODSTEP_MALY))
        ctk.CTkLabel(
            wiersz_tytulu, text=budowa["nazwa"], font=styl.NAGLOWEK_2, text_color=styl.KOLOR_TEKST_GLOWNY,
        ).pack(side="left")
        ctk.CTkLabel(
            wiersz_tytulu,
            text=formatowanie.formatuj_status_budowy(budowa["status"]),
            font=styl.CZCIONKA_ETYKIETA,
            text_color=formatowanie.kolor_statusu_budowy(budowa["status"]),
        ).pack(side="left", padx=(styl.ODSTEP_SREDNI, 0))

        wiersze_info = []
        if budowa.get("adres"):
            wiersze_info.append(("Adres", budowa["adres"]))
        if budowa.get("data_rozpoczecia"):
            wiersze_info.append(("Data rozpoczęcia", formatowanie.formatuj_date(budowa["data_rozpoczecia"])))
        if budowa.get("opis"):
            wiersze_info.append(("Opis", budowa["opis"]))
        for etykieta, wartosc in wiersze_info:
            wiersz = ctk.CTkFrame(naglowek, fg_color="transparent")
            wiersz.pack(fill="x", padx=styl.ODSTEP_SREDNI, pady=2)
            ctk.CTkLabel(
                wiersz, text=f"{etykieta}:", font=styl.CZCIONKA_ETYKIETA,
                text_color=styl.KOLOR_TEKST_DRUGORZEDNY, width=160, anchor="w",
            ).pack(side="left")
            ctk.CTkLabel(
                wiersz, text=wartosc, font=styl.CZCIONKA_TRESC, text_color=styl.KOLOR_TEKST_GLOWNY,
                anchor="w", wraplength=500, justify="left",
            ).pack(side="left")

        pasek_akcji = ctk.CTkFrame(naglowek, fg_color="transparent")
        pasek_akcji.pack(fill="x", padx=styl.ODSTEP_SREDNI, pady=(styl.ODSTEP_MALY, styl.ODSTEP_SREDNI))
        ctk.CTkButton(
            pasek_akcji, text="Edytuj", font=styl.CZCIONKA_TRESC, fg_color="transparent",
            border_width=1, border_color=styl.KOLOR_OBRAMOWANIE, text_color=styl.KOLOR_TEKST_GLOWNY,
            hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY, command=self._edytuj,
        ).pack(side="left")

        podsumowania_kwot = ctk.CTkFrame(
            self, fg_color=styl.KOLOR_KARTA, corner_radius=styl.PROMIEN_NAROZNIKA
        )
        podsumowania_kwot.grid(row=1, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_SREDNI))
        for etykieta, wartosc_grosze in [
            ("Szacunkowa wartość wydanego towaru (WZ)", podsumowanie["suma_wartosci_wydanego_towaru_grosze"]),
            ("Suma ofert", podsumowanie["suma_ofert_grosze"]),
        ]:
            wiersz = ctk.CTkFrame(podsumowania_kwot, fg_color="transparent")
            wiersz.pack(fill="x", padx=styl.ODSTEP_SREDNI, pady=(styl.ODSTEP_MALY, 0))
            ctk.CTkLabel(
                wiersz, text=etykieta, font=styl.CZCIONKA_TRESC, text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
            ).pack(side="left")
            ctk.CTkLabel(
                wiersz, text=formatowanie.formatuj_kwote(wartosc_grosze), font=styl.CZCIONKA_TRESC_POGRUBIONA,
                text_color=styl.KOLOR_TEKST_GLOWNY,
            ).pack(side="right")
        ctk.CTkFrame(podsumowania_kwot, fg_color="transparent", height=styl.ODSTEP_MALY).pack()

        ctk.CTkLabel(
            self, text="Dokumenty magazynowe", font=styl.NAGLOWEK_2, text_color=styl.KOLOR_TEKST_GLOWNY,
        ).grid(row=3, column=0, sticky="w", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_MALY))
        tabela_dokumentow = Tabela(self, kolumny=KOLUMNY_DOKUMENTOW, on_wiersz_kliknij=self._otworz_dokument)
        tabela_dokumentow.grid(row=4, column=0, sticky="nsew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_SREDNI))
        tabela_dokumentow.ustaw_dane(
            podsumowanie["dokumenty_magazynowe"],
            formatery={
                "typ": lambda d: formatowanie.formatuj_typ_dokumentu_magazynowego(d["typ"]),
                "data_dokumentu": lambda d: formatowanie.formatuj_date(d["data_dokumentu"]),
                "wartosc_grosze": lambda d: (
                    formatowanie.formatuj_kwote(d["wartosc_grosze"]) if d.get("wartosc_grosze") is not None else "—"
                ),
            },
        )

        ctk.CTkLabel(
            self, text="Oferty", font=styl.NAGLOWEK_2, text_color=styl.KOLOR_TEKST_GLOWNY,
        ).grid(row=5, column=0, sticky="w", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_MALY))
        tabela_ofert = Tabela(self, kolumny=KOLUMNY_OFERT, on_wiersz_kliknij=self._otworz_oferte)
        tabela_ofert.grid(row=6, column=0, sticky="nsew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_DUZY))
        tabela_ofert.ustaw_dane(
            podsumowanie["oferty"],
            formatery={
                "data_wystawienia": lambda o: formatowanie.formatuj_date(o["data_wystawienia"]),
                "status": lambda o: formatowanie.formatuj_status_oferty(o["status"]),
                "suma_brutto_grosze": lambda o: formatowanie.formatuj_kwote(o["suma_brutto_grosze"]),
            },
        )

    def _otworz_dokument(self, wiersz: dict) -> None:
        SzczegolyDokumentuMagazynowego(self, dokument_id=wiersz["id"])

    def _otworz_oferte(self, wiersz: dict) -> None:
        SzczegolyOferty(self, oferta_id=wiersz["id"])

    def _edytuj(self) -> None:
        FormularzBudowy(self, on_zapisano=self._po_edycji, budowa=self._podsumowanie["budowa"])

    def _po_edycji(self, _budowa: dict) -> None:
        self._on_zmiana()
        for dziecko in self.winfo_children():
            dziecko.destroy()
        self._etykieta_ladowania = ctk.CTkLabel(
            self, text="Ładowanie...", font=styl.CZCIONKA_TRESC, text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
        )
        self._etykieta_ladowania.pack(expand=True)
        self._zaladuj()
