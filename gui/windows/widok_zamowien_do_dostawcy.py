import customtkinter as ctk

from gui import api_client, formatowanie, ikony, nastawienia, styl
from gui.geometria import zawijaj_naglowek
from gui.watki import uruchom_w_tle
from gui.widgets_pomocnicze import komunikat_bledu
from gui.windows.baza_formularza import jedno_okno
from gui.windows.formularz_zamowienia_do_dostawcy import FormularzZamowieniaDoDostawcy
from gui.windows.szczegoly_zamowienia_do_dostawcy import SzczegolyZamowieniaDoDostawcy
from gui.windows.tabela import Tabela

KOLUMNY = [
    ("numer", "Numer", 2),
    ("dostawca", "Dostawca", 3),
    ("data_wystawienia", "Data wystawienia", 2),
    ("termin_realizacji", "Termin realizacji", 2),
    ("kwota_brutto", "Kwota brutto", 2),
    ("status", "Status", 2),
]

_KLUCZ_FILTR_STATUS = "filtr_status_zdd"
_KLUCZ_SORTOWANIE = "sortowanie_zdd"


class WidokZamowienDoDostawcy(ctk.CTkFrame):
    """Faza 29 - ZDD (Zamowienie do dostawcy), mirror WidokOfert (bez
    odpowiednika "wygasla" - ZDD nie ma statusu efektywnego liczonego z daty,
    tylko termin_realizacji jako informacyjny cel, nie termin waznosci)."""

    def __init__(self, master):
        super().__init__(master, fg_color=styl.KOLOR_TLO)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._dostawcy_wg_id: dict[int, str] = {}
        self._ostatnie_zamowienia: list[dict] = []
        self._etykiety_statusow = ["Wszystkie"] + list(
            formatowanie.ETYKIETY_STATUSU_ZDD.values()
        )
        self._klucze_wg_etykiety = {"Wszystkie": None, **{
            v: k for k, v in formatowanie.ETYKIETY_STATUSU_ZDD.items()
        }}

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
            text="Zamówienia do dostawców",
            font=styl.NAGLOWEK_1,
            text_color=styl.KOLOR_TEKST_GLOWNY,
        ).grid(row=0, column=0, sticky="w")

        self._pole_szukaj = ctk.CTkEntry(
            pasek_naglowka,
            font=styl.CZCIONKA_TRESC,
            width=220,
            placeholder_text="Szukaj po numerze lub dostawcy...",
        )
        self._pole_szukaj.grid(row=0, column=1, padx=(0, styl.ODSTEP_SREDNI))
        self._pole_szukaj.bind("<KeyRelease>", lambda _z: self._odswiez_tabele())

        ctk.CTkLabel(
            pasek_naglowka,
            text="Status:",
            font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
        ).grid(row=0, column=2, padx=(0, styl.ODSTEP_MALY))

        status_zapisany = nastawienia.wczytaj(_KLUCZ_FILTR_STATUS)
        etykieta_startowa = (
            formatowanie.ETYKIETY_STATUSU_ZDD.get(status_zapisany, "Wszystkie")
            if status_zapisany
            else "Wszystkie"
        )
        self._filtr_var = ctk.StringVar(value=etykieta_startowa)
        ctk.CTkOptionMenu(
            pasek_naglowka,
            values=self._etykiety_statusow,
            variable=self._filtr_var,
            command=lambda _wartosc: self._na_zmiane_filtra(),
        ).grid(row=0, column=3, padx=(0, styl.ODSTEP_SREDNI))

        ctk.CTkButton(
            pasek_naglowka,
            text="Nowe zamówienie",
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
            kolumny=KOLUMNY, kolumna_skracana="dostawca",
            on_wiersz_kliknij=self._otworz_szczegoly,
            sortowalne=True,
            sortowanie_poczatkowe=sortowanie_poczatkowe,
            on_zmiana_sortowania=lambda klucz, malejaco: nastawienia.zapisz(
                _KLUCZ_SORTOWANIE, [klucz, malejaco]
            ),
        )
        self._tabela.grid(
            row=2,
            column=0,
            sticky="nsew",
            padx=styl.ODSTEP_DUZY,
            pady=(0, styl.ODSTEP_DUZY),
        )

    def fokus_wyszukiwania(self) -> None:
        self._pole_szukaj.focus_set()

    def _na_zmiane_filtra(self) -> None:
        status_klucz = self._klucze_wg_etykiety.get(self._filtr_var.get())
        nastawienia.zapisz(_KLUCZ_FILTR_STATUS, status_klucz)
        self.odswiez()

    def odswiez(self) -> None:
        status_klucz = self._klucze_wg_etykiety.get(self._filtr_var.get())

        def zadanie():
            # tylko_aktywni=False celowo - zamowienie moze odnosic sie do
            # dostawcy, ktory zostal miedzyczasie dezaktywowany (soft-delete).
            dostawcy = api_client.pobierz_klientow(
                tylko_aktywni=False, limit=200, typ_kontrahenta="dostawca"
            )
            zamowienia = api_client.pobierz_zamowienia_do_dostawcy(
                status=status_klucz, limit=200
            )
            return dostawcy, zamowienia

        def sukces(wynik):
            dostawcy, zamowienia = wynik
            self._dostawcy_wg_id = {d["id"]: d["nazwa"] for d in dostawcy}
            self._ostatnie_zamowienia = zamowienia
            self._odswiez_tabele()

        def blad(e: api_client.ApiError) -> None:
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad, wskaznik=self._tabela)

    def _odswiez_tabele(self) -> None:
        zamowienia = self._ostatnie_zamowienia

        szukana_fraza = self._pole_szukaj.get().strip().lower()
        if szukana_fraza:
            zamowienia = [
                z
                for z in zamowienia
                if szukana_fraza in z["numer"].lower()
                or szukana_fraza
                in self._dostawcy_wg_id.get(z["dostawca_id"], "").lower()
            ]

        formatery = {
            "dostawca": lambda z: self._dostawcy_wg_id.get(
                z["dostawca_id"], f"#{z['dostawca_id']}"
            ),
            "data_wystawienia": lambda z: formatowanie.formatuj_date(
                z["data_wystawienia"]
            ),
            "termin_realizacji": lambda z: formatowanie.formatuj_date(
                z["termin_realizacji"]
            ),
            "kwota_brutto": lambda z: formatowanie.formatuj_kwote(
                z["suma_brutto_grosze"], z["waluta"]
            ),
            "status": lambda z: formatowanie.formatuj_status_zdd(z["status"]),
        }
        kolory = {
            "status": lambda z: formatowanie.kolor_statusu_zdd(z["status"]),
        }
        klucze_sortowania = {
            "dostawca": lambda z: self._dostawcy_wg_id.get(z["dostawca_id"], ""),
            "kwota_brutto": lambda z: z["suma_brutto_grosze"],
            "status": lambda z: z["status"],
        }
        self._tabela.ustaw_dane(
            zamowienia, formatery=formatery, kolory=kolory, klucze_sortowania=klucze_sortowania
        )

    @jedno_okno
    def _otworz_szczegoly(self, wiersz: dict) -> None:
        nazwa_dostawcy = self._dostawcy_wg_id.get(wiersz["dostawca_id"])
        return SzczegolyZamowieniaDoDostawcy(
            self,
            zamowienie_id=wiersz["id"],
            nazwa_dostawcy=nazwa_dostawcy,
            on_zmiana=self.odswiez,
        )

    @jedno_okno
    def _otworz_formularz(self) -> None:
        return FormularzZamowieniaDoDostawcy(self, on_zapisano=self.odswiez)
