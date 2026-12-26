import os
from tkinter import filedialog
from typing import Callable

import customtkinter as ctk

from gui import api_client, formatowanie, styl
from gui.drukowanie import drukuj_pdf
from gui.integracje_gui import sprawdz_biala_liste
from gui.watki import uruchom_w_tle
from gui.geometria import uklad_szczegolow, zawijaj_pasek
from gui.widgets_pomocnicze import (
    etykieta_srodowiska_ksef,
    komunikat_bledu,
    komunikat_info,
    pokaz_toast,
    potwierdz,
    ustaw_tekst_ladowania,
)
from gui.windows.baza_formularza import OknoFormularza
from gui.windows.formularz_faktury import FormularzFaktury
from gui.windows.formularz_platnosci import FormularzPlatnosci
from gui.windows.formularz_wysylki_email import FormularzWysylkiEmail
from gui.windows.formularz_wz_z_faktury import FormularzWzZFaktury, dopasuj_pozycje_do_produktow
from gui.windows.szczegoly_dokumentu_magazynowego import SzczegolyDokumentuMagazynowego
from gui.windows.tabela import Tabela

KOLUMNY_POZYCJI = [
    ("nazwa", "Nazwa", 3),
    ("ilosc", "Ilość", 1),
    ("jednostka_miary", "J.m.", 1),
    ("cena_netto_grosze", "Cena netto", 2),
    ("stawka_vat", "VAT", 1),
    ("wartosc_netto_grosze", "Wartość netto", 2),
    ("wartosc_vat_grosze", "Kwota VAT", 2),
    ("wartosc_brutto_grosze", "Wartość brutto", 2),
]

KOLUMNY_PLATNOSCI = [
    ("data_platnosci", "Data", 2),
    ("kwota_grosze", "Kwota", 2),
    ("notatka", "Notatka", 4),
]

KOLUMNY_PRZYPOMNIEN = [
    ("typ", "Rodzaj", 3),
    ("adres_email", "Adres e-mail", 3),
    ("wyslano_o", "Wysłano", 2),
]

KOLUMNY_HISTORII = [
    ("utworzono", "Data", 2),
    ("rodzaj_zdarzenia", "Zdarzenie", 2),
    ("opis", "Opis", 5),
    ("wykonawca", "Wykonał", 2),
]

ETYKIETY_STAWEK_VAT = {"23": "23%", "8": "8%", "5": "5%", "0": "0%", "zw": "zw."}

# Statusy faktury, dla ktorych rejestrowanie platnosci nie ma sensu biznesowego
# (mirror app/services/platnosci.py STATUSY_BLOKUJACE_PLATNOSC).
STATUSY_BLOKUJACE_PLATNOSC = frozenset({"robocza", "anulowana"})

# Statusy, dla ktorych generowanie WZ (Faza 19) nie ma sensu - dokument roboczy
# jeszcze nie jest "prawdziwa" sprzedaza, anulowana nigdy nia nie byla. Wartosci
# pokrywaja sie z STATUSY_BLOKUJACE_PLATNOSC, ale to niezalezna decyzja biznesowa
# (WZ dotyczy wydania towaru, nie platnosci), stad osobna stala.
STATUSY_NIEUZYTECZNE_DLA_WZ = frozenset({"robocza", "anulowana"})


def akcje_ksef(faktura: dict) -> tuple[bool, bool]:
    """(czy pokazac wysylke, czy pokazac sprawdzenie statusu). Dopoki serwer
    pracuje nad faktura albo wynik jest nieznany, wysylki nie ma."""
    status_ksef = faktura["status_ksef"]
    w_trakcie = faktura.get("ksef_w_trakcie", False)
    wyslij = (
        not w_trakcie
        and faktura["status"] not in ("robocza", "anulowana")
        and status_ksef in ("nie_wyslana", "odrzucona")
    )
    sprawdz = (
        w_trakcie
        or status_ksef == "wysylanie_w_toku"
        or (
            status_ksef == "przyjeta"
            # Bez numerow referencyjnych UPO nie da sie pobrac - nie kusimy.
            and (
                not faktura.get("ma_xml_ksef")
                or (not faktura.get("ma_upo") and faktura.get("mozna_pobrac_upo", True))
            )
        )
    )
    return wyslij, sprawdz


class SzczegolyFaktury(OknoFormularza):
    def __init__(
        self,
        master,
        faktura_id: int,
        nazwa_klienta: str | None = None,
        on_zmiana: Callable[[], None] | None = None,
    ):
        super().__init__(master)
        self.title("Szczegóły faktury")
        self.geometry("960x780")

        self._faktura_id = faktura_id
        self._faktura: dict | None = None
        self._platnosci: list[dict] = []
        self._historia_przypomnien: list[dict] = []
        self._historia_zmian: list[dict] = []
        self._firma: dict | None = None
        self._srodowisko_ksef = "testowe"
        self._produkty_magazynowe: list[dict] = []
        self._wz_istniejaca: dict | None = None
        self._nazwa_klienta = nazwa_klienta
        self._on_zmiana = on_zmiana or (lambda: None)

        self._etykieta_ladowania = ctk.CTkLabel(
            self,
            text="Ładowanie...",
            font=styl.CZCIONKA_TRESC,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
        )
        self._etykieta_ladowania.pack(expand=True)

        self._zaladuj(faktura_id)

    def _zaladuj(self, faktura_id: int) -> None:
        def zadanie():
            faktura = api_client.pobierz_fakture(faktura_id)
            nazwa_klienta = self._nazwa_klienta
            if nazwa_klienta is None:
                klient = api_client.pobierz_klienta(faktura["klient_id"])
                nazwa_klienta = klient["nazwa"]
            platnosci = api_client.pobierz_platnosci_faktury(faktura_id)
            try:
                firma = api_client.pobierz_firme()
            except api_client.ApiError:
                # Dane firmy moga byc jeszcze nieuzupelnione (patrz Ustawienia) -
                # to nie powinno blokowac wyswietlenia samej faktury, po prostu
                # przycisk sprawdzenia bialej listy sie wtedy nie pojawi.
                firma = None
            try:
                srodowisko_ksef = api_client.pobierz_ustawienia_ksef()["srodowisko"]
            except api_client.ApiError:
                srodowisko_ksef = "testowe"
            try:
                produkty = api_client.pobierz_produkty(tylko_aktywne=True, limit=200)
            except api_client.ApiError:
                # Best-effort jak firma/srodowisko_ksef wyzej - jesli sie nie
                # uda, przycisk WZ (Faza 19) po prostu sie nie pokaze.
                produkty = []
            try:
                wz_istniejace = api_client.pobierz_dokumenty_magazynowe(
                    typ="wz", faktura_powiazana_id=faktura_id, limit=1
                )
            except api_client.ApiError:
                wz_istniejace = []
            try:
                historia_przypomnien = api_client.pobierz_historie_przypomnien_faktury(faktura_id)
            except api_client.ApiError:
                historia_przypomnien = []
            try:
                historia_zmian = api_client.pobierz_historie_zmian("faktura", faktura_id)
            except api_client.ApiError:
                historia_zmian = []
            return (
                faktura, nazwa_klienta, platnosci, firma, srodowisko_ksef,
                produkty, wz_istniejace, historia_przypomnien, historia_zmian,
            )

        def sukces(wynik) -> None:
            (
                faktura, nazwa_klienta, platnosci, firma, srodowisko_ksef,
                produkty, wz_istniejace, historia_przypomnien, historia_zmian,
            ) = wynik
            self._faktura = faktura
            self._nazwa_klienta = nazwa_klienta
            self._platnosci = platnosci
            self._historia_przypomnien = historia_przypomnien
            self._historia_zmian = historia_zmian
            self._firma = firma
            self._srodowisko_ksef = srodowisko_ksef
            # Tylko towary magazynowe - uslugi nigdy nie wystepuja w dokumentach
            # magazynowych (CLAUDE.md, regula 5).
            self._produkty_magazynowe = [p for p in produkty if p["jest_magazynowy"]]
            self._wz_istniejaca = wz_istniejace[0] if wz_istniejace else None
            self._etykieta_ladowania.destroy()
            self._zbuduj_widok(faktura)

        def blad(e: api_client.ApiError) -> None:
            komunikat_bledu(self, e.komunikat)
            self.destroy()

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _zbuduj_widok(self, faktura: dict) -> None:
        tresc, stopka = uklad_szczegolow(self)
        tresc.grid_rowconfigure(2, weight=1)

        naglowek = ctk.CTkFrame(
            tresc, **styl.KARTA
        )
        naglowek.grid(
            row=0, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=styl.ODSTEP_DUZY
        )

        tytul_tekst = (
            f"{formatowanie.formatuj_typ_dokumentu(faktura['typ_dokumentu'])} "
            f"— {faktura['numer']}"
        )
        ctk.CTkLabel(
            naglowek,
            text=tytul_tekst,
            font=styl.NAGLOWEK_2,
            text_color=styl.KOLOR_TEKST_GLOWNY,
        ).pack(anchor="w", padx=styl.ODSTEP_SREDNI, pady=(styl.ODSTEP_SREDNI, styl.ODSTEP_MALY))

        waluta_tekst = faktura["waluta"]
        if faktura["waluta"] != "PLN":
            waluta_tekst += f" (kurs {faktura['kurs_waluty']})"

        status_efektywny = faktura.get("status_efektywny", faktura["status"])
        wiersze_info = [
            ("Klient", self._nazwa_klienta or f"#{faktura['klient_id']}", None),
            (
                "Status",
                formatowanie.formatuj_status(status_efektywny),
                formatowanie.kolor_statusu(status_efektywny),
            ),
            (
                "Status KSeF",
                formatowanie.formatuj_status_ksef(faktura["status_ksef"]),
                formatowanie.kolor_statusu_ksef(faktura["status_ksef"]),
            ),
            (
                "Data wystawienia",
                formatowanie.formatuj_date(faktura["data_wystawienia"]),
                None,
            ),
            (
                "Data sprzedaży",
                formatowanie.formatuj_date(faktura["data_sprzedazy"]),
                None,
            ),
            (
                "Termin płatności",
                formatowanie.formatuj_date(faktura["termin_platnosci"]),
                None,
            ),
            ("Waluta", waluta_tekst, None),
            (
                "Split payment (MPP)",
                "Tak — wymagana adnotacja" if faktura.get("wymaga_mpp") else "Nie",
                styl.KOLOR_OSTRZEZENIE if faktura.get("wymaga_mpp") else None,
            ),
        ]
        if faktura.get("ksef_w_trakcie"):
            wiersze_info.append(
                (
                    "Operacja KSeF",
                    "Trwa - nie wysyłaj ponownie. Sprawdź status za chwilę.",
                    styl.KOLOR_OSTRZEZENIE,
                )
            )
        if faktura.get("numer_ksef"):
            etykieta_numeru = (
                "Numer KSeF"
                if faktura["status_ksef"] == "przyjeta"
                else "Numer KSeF oryginału (duplikat)"
            )
            wiersze_info.append((etykieta_numeru, faktura["numer_ksef"], None))
        if faktura.get("przyczyna_korekty"):
            wiersze_info.append(("Przyczyna korekty", faktura["przyczyna_korekty"], None))
        if faktura["status_ksef"] == "odrzucona" and faktura.get("przyczyna_odrzucenia_ksef"):
            wiersze_info.append(
                ("Przyczyna odrzucenia KSeF", faktura["przyczyna_odrzucenia_ksef"], styl.KOLOR_BLAD)
            )

        for etykieta, wartosc, kolor in wiersze_info:
            wiersz = ctk.CTkFrame(naglowek, fg_color="transparent")
            wiersz.pack(fill="x", padx=styl.ODSTEP_SREDNI, pady=2)
            ctk.CTkLabel(
                wiersz,
                text=f"{etykieta}:",
                font=styl.CZCIONKA_ETYKIETA,
                text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
                width=160,
                anchor="w",
            ).pack(side="left")
            ctk.CTkLabel(
                wiersz,
                text=wartosc,
                font=styl.CZCIONKA_TRESC_POGRUBIONA if kolor else styl.CZCIONKA_TRESC,
                text_color=kolor or styl.KOLOR_TEKST_GLOWNY,
                anchor="w",
                wraplength=500,
                justify="left",
            ).pack(side="left")

        ctk.CTkFrame(naglowek, fg_color="transparent", width=1, height=styl.ODSTEP_MALY).pack(pady=(0, 1))

        ctk.CTkLabel(
            tresc,
            text="Pozycje",
            font=styl.NAGLOWEK_2,
            text_color=styl.KOLOR_TEKST_GLOWNY,
        ).grid(row=1, column=0, sticky="w", padx=styl.ODSTEP_DUZY)

        tabela_pozycji = Tabela(tresc, kolumny=KOLUMNY_POZYCJI, kolumna_skracana="nazwa")
        tabela_pozycji.grid(
            row=2,
            column=0,
            sticky="nsew",
            padx=styl.ODSTEP_DUZY,
            pady=(styl.ODSTEP_MALY, styl.ODSTEP_MALY),
        )
        formatery = {
            "ilosc": lambda p: formatowanie.formatuj_ilosc(p["ilosc"]),
            "cena_netto_grosze": lambda p: formatowanie.formatuj_kwote(
                p["cena_netto_grosze"], faktura["waluta"]
            ),
            "stawka_vat": lambda p: ETYKIETY_STAWEK_VAT.get(
                p["stawka_vat"], p["stawka_vat"]
            ),
            "wartosc_netto_grosze": lambda p: formatowanie.formatuj_kwote(
                p["wartosc_netto_grosze"], faktura["waluta"]
            ),
            "wartosc_vat_grosze": lambda p: formatowanie.formatuj_kwote(
                p["wartosc_vat_grosze"], faktura["waluta"]
            ),
            "wartosc_brutto_grosze": lambda p: formatowanie.formatuj_kwote(
                p["wartosc_brutto_grosze"], faktura["waluta"]
            ),
        }
        tabela_pozycji.ustaw_dane(faktura["pozycje"], formatery=formatery)

        podsumowanie = ctk.CTkFrame(
            tresc, **styl.KARTA
        )
        podsumowanie.grid(
            row=3, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_SREDNI)
        )
        for etykieta, wartosc_grosze, kolor in [
            ("Razem netto", faktura["suma_netto_grosze"], None),
            ("Razem VAT", faktura["suma_vat_grosze"], None),
            ("Razem brutto", faktura["suma_brutto_grosze"], None),
            ("Zapłacono", faktura["suma_wplat_grosze"], styl.KOLOR_SUKCES),
            (
                "Pozostało do zapłaty",
                faktura["kwota_pozostala_grosze"],
                styl.KOLOR_BLAD if faktura["kwota_pozostala_grosze"] > 0 else styl.KOLOR_SUKCES,
            ),
        ]:
            wiersz = ctk.CTkFrame(podsumowanie, fg_color="transparent")
            wiersz.pack(fill="x", padx=styl.ODSTEP_SREDNI, pady=(styl.ODSTEP_MALY, 0))
            ctk.CTkLabel(
                wiersz,
                text=etykieta,
                font=styl.CZCIONKA_TRESC,
                text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
            ).pack(side="left")
            ctk.CTkLabel(
                wiersz,
                text=formatowanie.formatuj_kwote(wartosc_grosze, faktura["waluta"]),
                font=styl.CZCIONKA_TRESC_POGRUBIONA,
                text_color=kolor or styl.KOLOR_TEKST_GLOWNY,
            ).pack(side="right")
        ctk.CTkFrame(podsumowanie, fg_color="transparent", width=1, height=styl.ODSTEP_MALY).pack(pady=(0, 1))

        ctk.CTkLabel(
            tresc,
            text="Płatności",
            font=styl.NAGLOWEK_2,
            text_color=styl.KOLOR_TEKST_GLOWNY,
        ).grid(row=4, column=0, sticky="w", padx=styl.ODSTEP_DUZY)

        tabela_platnosci = Tabela(tresc, kolumny=KOLUMNY_PLATNOSCI, height=130)
        tabela_platnosci.grid(
            row=5,
            column=0,
            sticky="ew",
            padx=styl.ODSTEP_DUZY,
            pady=(styl.ODSTEP_MALY, styl.ODSTEP_MALY),
        )
        formatery_platnosci = {
            "data_platnosci": lambda p: formatowanie.formatuj_date(p["data_platnosci"]),
            "kwota_grosze": lambda p: formatowanie.formatuj_kwote(
                p["kwota_grosze"], faktura["waluta"]
            ),
            "notatka": lambda p: p.get("notatka") or "",
        }
        tabela_platnosci.ustaw_dane(self._platnosci, formatery=formatery_platnosci)

        pasek_akcji = ctk.CTkFrame(stopka, fg_color="transparent")
        pasek_akcji.grid(
            row=6, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_DUZY)
        )

        self._przycisk_pdf = ctk.CTkButton(
            pasek_akcji,
            text="Pobierz PDF",
            font=styl.CZCIONKA_TRESC,
            fg_color=styl.KOLOR_AKCENT,
            hover_color=styl.KOLOR_AKCENT_HOVER,
            command=self._pobierz_pdf,
        )
        self._przycisk_pdf.pack(side="left", padx=(0, styl.ODSTEP_MALY))

        self._przycisk_drukuj = ctk.CTkButton(
            pasek_akcji,
            text="Drukuj",
            font=styl.CZCIONKA_TRESC,
            fg_color="transparent",
            border_width=1,
            border_color=styl.KOLOR_OBRAMOWANIE,
            text_color=styl.KOLOR_TEKST_GLOWNY,
            hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
            command=self._drukuj,
        )
        self._przycisk_drukuj.pack(side="left", padx=(0, styl.ODSTEP_MALY))

        self._przycisk_email = ctk.CTkButton(
            pasek_akcji,
            text="Wyślij mailem",
            font=styl.CZCIONKA_TRESC,
            fg_color="transparent",
            border_width=1,
            border_color=styl.KOLOR_OBRAMOWANIE,
            text_color=styl.KOLOR_TEKST_GLOWNY,
            hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
            command=self._wyslij_email,
        )
        self._przycisk_email.pack(side="left", padx=(0, styl.ODSTEP_MALY))

        if faktura["status"] == "robocza":
            ctk.CTkButton(
                pasek_akcji,
                text="Edytuj",
                font=styl.CZCIONKA_TRESC,
                fg_color="transparent",
                border_width=1,
                border_color=styl.KOLOR_OBRAMOWANIE,
                text_color=styl.KOLOR_TEKST_GLOWNY,
                hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                command=self._edytuj,
            ).pack(side="left")

        pokaz_wyslij, pokaz_sprawdz = akcje_ksef(faktura)
        if pokaz_wyslij:
            self._przycisk_ksef = ctk.CTkButton(
                pasek_akcji,
                text=(
                    "Wyślij ponownie do KSeF"
                    if faktura["status_ksef"] == "odrzucona"
                    else "Wyślij do KSeF"
                ),
                font=styl.CZCIONKA_TRESC,
                fg_color="transparent",
                border_width=1,
                border_color=styl.KOLOR_OBRAMOWANIE,
                text_color=styl.KOLOR_TEKST_GLOWNY,
                hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                command=self._wyslij_do_ksef,
            )
            self._przycisk_ksef.pack(side="left", padx=(styl.ODSTEP_MALY, 0))
            # Bezpieczenstwo (Faza 12D): zawsze widoczne, do ktorego srodowiska
            # KSeF trafi ta wysylka - zeby nigdy nie bylo watpliwosci czy to
            # sandbox czy prawdziwy system rzadowy.
            etykieta_srodowiska_ksef(pasek_akcji, self._srodowisko_ksef).pack(
                side="right", padx=(styl.ODSTEP_MALY, 0), ipady=2, ipadx=styl.ODSTEP_MALY
            )

        # Przerwana wysylka albo przyjeta faktura bez UPO - tylko odczyt z KSeF,
        # nic nie jest wysylane ponownie.
        if pokaz_sprawdz:
            self._przycisk_status_ksef = ctk.CTkButton(
                pasek_akcji,
                text="Sprawdź status KSeF",
                font=styl.CZCIONKA_TRESC,
                fg_color="transparent",
                border_width=1,
                border_color=styl.KOLOR_OBRAMOWANIE,
                text_color=styl.KOLOR_TEKST_GLOWNY,
                hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                # W trakcie pracy serwera wystarczy odczytac aktualny stan.
                command=(
                    self._odswiez_okno
                    if faktura.get("ksef_w_trakcie")
                    else self._sprawdz_status_ksef
                ),
            )
            self._przycisk_status_ksef.pack(side="left", padx=(styl.ODSTEP_MALY, 0))
            # Srodowisko, do ktorego szla ta faktura, nie to z Ustawien.
            etykieta_srodowiska_ksef(
                pasek_akcji, faktura.get("ksef_srodowisko") or self._srodowisko_ksef
            ).pack(
                side="right", padx=(styl.ODSTEP_MALY, 0), ipady=2, ipadx=styl.ODSTEP_MALY
            )

        if faktura.get("ma_upo"):
            self._przycisk_upo = ctk.CTkButton(
                pasek_akcji,
                text="Pobierz UPO",
                font=styl.CZCIONKA_TRESC,
                fg_color="transparent",
                border_width=1,
                border_color=styl.KOLOR_OBRAMOWANIE,
                text_color=styl.KOLOR_TEKST_GLOWNY,
                hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                command=self._pobierz_upo,
            )
            self._przycisk_upo.pack(side="left", padx=(styl.ODSTEP_MALY, 0))

        if (
            faktura["status"] not in STATUSY_BLOKUJACE_PLATNOSC
            and faktura["kwota_pozostala_grosze"] > 0
        ):
            ctk.CTkButton(
                pasek_akcji,
                text="Dodaj płatność",
                font=styl.CZCIONKA_TRESC,
                fg_color="transparent",
                border_width=1,
                border_color=styl.KOLOR_OBRAMOWANIE,
                text_color=styl.KOLOR_TEKST_GLOWNY,
                hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                command=self._dodaj_platnosc,
            ).pack(side="left", padx=(styl.ODSTEP_MALY, 0))

        if self._firma is not None and self._firma.get("nip"):
            pasek_bialej_listy = ctk.CTkFrame(tresc, fg_color="transparent")
            pasek_bialej_listy.grid(
                row=7, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_DUZY)
            )
            self._przycisk_biala_lista = ctk.CTkButton(
                pasek_bialej_listy,
                text="Sprawdź w białej liście",
                font=styl.CZCIONKA_TRESC,
                fg_color="transparent",
                border_width=1,
                border_color=styl.KOLOR_OBRAMOWANIE,
                text_color=styl.KOLOR_TEKST_GLOWNY,
                hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                command=self._sprawdz_biala_liste,
            )
            self._przycisk_biala_lista.pack(side="left")
            self._etykieta_biala_lista = ctk.CTkLabel(
                pasek_bialej_listy,
                text="Sprawdza NIP i konto bankowe własnej firmy wydrukowane na tej fakturze.",
                font=styl.CZCIONKA_DROBNA,
                text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
                anchor="w",
                wraplength=560,
                justify="left",
            )
            self._etykieta_biala_lista.pack(side="left", padx=(styl.ODSTEP_MALY, 0))

        if faktura["status"] not in STATUSY_NIEUZYTECZNE_DLA_WZ:
            pasek_wz = ctk.CTkFrame(tresc, fg_color="transparent")
            pasek_wz.grid(
                row=8, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_DUZY)
            )
            if self._wz_istniejaca is not None:
                ctk.CTkButton(
                    pasek_wz,
                    text=f"WZ już wygenerowane: {self._wz_istniejaca['numer']}",
                    font=styl.CZCIONKA_TRESC,
                    fg_color="transparent",
                    border_width=1,
                    border_color=styl.KOLOR_OBRAMOWANIE,
                    text_color=styl.KOLOR_TEKST_GLOWNY,
                    hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                    command=self._otworz_wz_istniejace,
                ).pack(side="left")
            else:
                dopasowane, _pominiete = dopasuj_pozycje_do_produktow(
                    faktura["pozycje"], self._produkty_magazynowe
                )
                if dopasowane:
                    ctk.CTkButton(
                        pasek_wz,
                        text="Wygeneruj WZ z tej faktury",
                        font=styl.CZCIONKA_TRESC,
                        fg_color="transparent",
                        border_width=1,
                        border_color=styl.KOLOR_OBRAMOWANIE,
                        text_color=styl.KOLOR_TEKST_GLOWNY,
                        hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                        command=self._wygeneruj_wz,
                    ).pack(side="left")
                else:
                    ctk.CTkButton(
                        pasek_wz,
                        text="Wygeneruj WZ z tej faktury",
                        font=styl.CZCIONKA_TRESC,
                        fg_color="transparent",
                        border_width=1,
                        border_color=styl.KOLOR_OBRAMOWANIE,
                        text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
                        state="disabled",
                    ).pack(side="left")
                    ctk.CTkLabel(
                        pasek_wz,
                        text="Ta faktura nie zawiera pozycji odpowiadających towarom magazynowym.",
                        font=styl.CZCIONKA_DROBNA,
                        text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
                        anchor="w",
                        wraplength=560,
                        justify="left",
                    ).pack(side="left", padx=(styl.ODSTEP_MALY, 0))

        if self._historia_przypomnien:
            ctk.CTkLabel(
                tresc,
                text="Historia przypomnień o płatności",
                font=styl.NAGLOWEK_2,
                text_color=styl.KOLOR_TEKST_GLOWNY,
            ).grid(row=9, column=0, sticky="w", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_MALY))

            tabela_przypomnien = Tabela(tresc, kolumny=KOLUMNY_PRZYPOMNIEN, height=110)
            tabela_przypomnien.grid(
                row=10, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_DUZY)
            )
            formatery_przypomnien = {
                "typ": lambda p: formatowanie.formatuj_typ_przypomnienia(p["typ"]),
                "wyslano_o": lambda p: formatowanie.formatuj_data_czas(p["wyslano_o"]),
            }
            tabela_przypomnien.ustaw_dane(self._historia_przypomnien, formatery=formatery_przypomnien)

        ctk.CTkLabel(
            tresc,
            text="Historia zmian",
            font=styl.NAGLOWEK_2,
            text_color=styl.KOLOR_TEKST_GLOWNY,
        ).grid(row=11, column=0, sticky="w", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_MALY))

        tabela_historii = Tabela(tresc, kolumny=KOLUMNY_HISTORII, height=150)
        tabela_historii.grid(
            row=12, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_DUZY)
        )
        formatery_historii = {
            "utworzono": lambda w: formatowanie.formatuj_data_czas(w["utworzono"]),
            "rodzaj_zdarzenia": lambda w: formatowanie.formatuj_rodzaj_zdarzenia_historii(
                w["rodzaj_zdarzenia"]
            ),
            "wykonawca": lambda w: w.get("wykonawca") or "—",
        }
        tabela_historii.ustaw_dane(self._historia_zmian, formatery=formatery_historii)

        zawijaj_pasek(pasek_akcji)

    def _wygeneruj_wz(self) -> None:
        FormularzWzZFaktury(
            self,
            faktura=self._faktura,
            produkty_magazynowe=self._produkty_magazynowe,
            on_zapisano=self._po_wygenerowaniu_wz,
        )

    def _po_wygenerowaniu_wz(self) -> None:
        # Ten sam wzorzec odswiezenia calego okna co _po_dodaniu_platnosci/_po_edycji.
        faktura_id = self._faktura_id
        nazwa_klienta = self._nazwa_klienta
        on_zmiana = self._on_zmiana
        master = self.master
        on_zmiana()
        self.destroy()
        SzczegolyFaktury(
            master, faktura_id=faktura_id, nazwa_klienta=nazwa_klienta, on_zmiana=on_zmiana
        )

    def _otworz_wz_istniejace(self) -> None:
        SzczegolyDokumentuMagazynowego(self, self._wz_istniejaca["id"])

    def _sprawdz_biala_liste(self) -> None:
        sprawdz_biala_liste(
            self,
            self._firma["nip"],
            self._przycisk_biala_lista,
            self._etykieta_biala_lista,
            numer_konta=self._firma.get("bank_numer_konta"),
            faktura_id=self._faktura_id,
        )

    def _dodaj_platnosc(self) -> None:
        FormularzPlatnosci(
            self,
            faktura_id=self._faktura_id,
            kwota_pozostala_grosze=self._faktura["kwota_pozostala_grosze"],
            waluta=self._faktura["waluta"],
            on_zapisano=self._po_dodaniu_platnosci,
        )

    def _po_dodaniu_platnosci(self) -> None:
        # Okno szczegolow jest budowane raz w _zbuduj_widok (bez sciezki do
        # przebudowy w miejscu) - zamiast usuwac i ponownie dodawac widgety,
        # po prostu odswiezamy liste u rodzica i otwieramy nowe okno szczegolow
        # z aktualnymi danymi w miejsce tego.
        faktura_id = self._faktura_id
        nazwa_klienta = self._nazwa_klienta
        on_zmiana = self._on_zmiana
        master = self.master
        on_zmiana()
        self.destroy()
        SzczegolyFaktury(
            master,
            faktura_id=faktura_id,
            nazwa_klienta=nazwa_klienta,
            on_zmiana=on_zmiana,
        )

    def _pobierz_pdf(self) -> None:
        ustaw_tekst_ladowania(self._przycisk_pdf, True, "Pobierz PDF", "Generowanie PDF...")

        def zadanie():
            return api_client.pobierz_pdf_faktury(self._faktura_id)

        def sukces(tresc: bytes) -> None:
            ustaw_tekst_ladowania(self._przycisk_pdf, False, "Pobierz PDF")
            numer_bezpieczny = self._faktura["numer"].replace("/", "_")
            sciezka = filedialog.asksaveasfilename(
                parent=self,
                title="Zapisz fakturę jako PDF",
                defaultextension=".pdf",
                initialfile=f"faktura_{numer_bezpieczny}.pdf",
                filetypes=[("Plik PDF", "*.pdf")],
            )
            if not sciezka:
                return
            try:
                with open(sciezka, "wb") as plik:
                    plik.write(tresc)
            except OSError as e:
                komunikat_bledu(self, f"Nie udało się zapisać pliku: {e}")
                return
            if potwierdz(
                self,
                f"Zapisano plik:\n{sciezka}\n\nOtworzyć go teraz?",
                tytul="Zapisano",
                tekst_tak="Otwórz",
                tekst_nie="Zamknij",
            ):
                os.startfile(sciezka)

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_pdf, False, "Pobierz PDF")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _drukuj(self) -> None:
        ustaw_tekst_ladowania(self._przycisk_drukuj, True, "Drukuj", "Przygotowywanie wydruku...")

        def zadanie():
            tresc = api_client.pobierz_pdf_faktury(self._faktura_id)
            drukuj_pdf(tresc)

        def sukces(_wynik) -> None:
            ustaw_tekst_ladowania(self._przycisk_drukuj, False, "Drukuj")
            pokaz_toast(self, "Dokument wysłany do druku.", typ="sukces")

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_drukuj, False, "Drukuj")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _wyslij_email(self) -> None:
        ustaw_tekst_ladowania(self._przycisk_email, True, "Wyślij mailem", "Przygotowywanie...")

        def zadanie():
            try:
                klient = api_client.pobierz_klienta(self._faktura["klient_id"])
                return klient.get("email")
            except api_client.ApiError:
                # Best-effort - brak domyslnego adresu nie moze zablokowac
                # otwarcia dialogu, uzytkownik zawsze moze wpisac adres recznie.
                return None

        def sukces(adres_domyslny: str | None) -> None:
            ustaw_tekst_ladowania(self._przycisk_email, False, "Wyślij mailem")
            FormularzWysylkiEmail(
                self,
                tytul_dokumentu=f"Faktura {self._faktura['numer']}",
                adres_domyslny=adres_domyslny,
                zadanie_wysylki=lambda adres: api_client.wyslij_fakture_email(self._faktura_id, adres),
            )

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_email, False, "Wyślij mailem")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _wyslij_do_ksef(self) -> None:
        # Bezpieczenstwo (Faza 12D): srodowisko mogl zdazyc zmienic sie w
        # Ustawieniach PO otwarciu tego okna (appka nie jest jednookienkowa) -
        # odczytujemy je na nowo TERAZ, tuz przed faktyczna wysylka, zamiast
        # ufac wartosci zaladowanej przy otwarciu okna (self._srodowisko_ksef).
        tekst_zwykly = self._przycisk_ksef.cget("text")
        # Blokada juz teraz, przed odczytem srodowiska - inaczej drugie
        # klikniecie wyslaloby dwa razy i otworzylo dwa okna.
        ustaw_tekst_ladowania(self._przycisk_ksef, True, tekst_zwykly, "Sprawdzanie ustawień...")

        def zadanie_sprawdz():
            try:
                return api_client.pobierz_ustawienia_ksef()["srodowisko"]
            except api_client.ApiError:
                return self._srodowisko_ksef

        def sukces_sprawdz(srodowisko: str) -> None:
            self._srodowisko_ksef = srodowisko
            if srodowisko == "produkcyjne" and not potwierdz(
                self,
                "Zamierzasz wysłać tę fakturę do PRODUKCYJNEGO systemu KSeF, z "
                "rzeczywistymi konsekwencjami prawnymi i finansowymi.\n\n"
                "Czy na pewno chcesz kontynuować?",
                tytul="Wysyłka do środowiska produkcyjnego KSeF",
                tekst_tak="Wyślij do produkcji",
                niebezpieczne=True,
            ):
                ustaw_tekst_ladowania(self._przycisk_ksef, False, tekst_zwykly)
                return
            self._wyslij_do_ksef_faktycznie(tekst_zwykly)

        def blad_sprawdz(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_ksef, False, tekst_zwykly)
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie_sprawdz, sukces_sprawdz, blad_sprawdz)

    def _wyslij_do_ksef_faktycznie(self, tekst_zwykly: str) -> None:
        ustaw_tekst_ladowania(
            self._przycisk_ksef, True, tekst_zwykly, "Wysyłanie do KSeF..."
        )

        self._wykonaj_operacje_ksef(api_client.wyslij_fakture_do_ksef)

    def _sprawdz_status_ksef(self) -> None:
        ustaw_tekst_ladowania(
            self._przycisk_status_ksef, True, "Sprawdź status KSeF", "Sprawdzanie..."
        )
        self._wykonaj_operacje_ksef(api_client.sprawdz_status_ksef)

    def _wykonaj_operacje_ksef(self, operacja) -> None:
        def zadanie():
            return operacja(self._faktura_id)

        def sukces(wynik: dict) -> None:
            if wynik["powodzenie"]:
                komunikat_info(self, wynik["komunikat"])
            else:
                komunikat_bledu(self, wynik["komunikat"])
            # Status KSeF/numer/UPO/przyczyna odrzucenia mogly sie zmienic
            # niezaleznie od wyniku (patrz ksef_service.wyslij_fakture_do_ksef) -
            # przeladuj cale okno z aktualnymi danymi.
            self._odswiez_okno()

        def blad(e: api_client.ApiError) -> None:
            # Po przekroczeniu czasu serwer moze nadal pracowac - stary przycisk
            # nie moze wrocic do zycia, o akcjach decyduje swiezy stan faktury.
            komunikat_bledu(self, e.komunikat)
            self._odswiez_okno()

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _odswiez_okno(self) -> None:
        faktura_id = self._faktura_id
        nazwa_klienta = self._nazwa_klienta
        on_zmiana = self._on_zmiana
        master = self.master
        on_zmiana()
        self.destroy()
        SzczegolyFaktury(
            master, faktura_id=faktura_id, nazwa_klienta=nazwa_klienta, on_zmiana=on_zmiana
        )

    def _pobierz_upo(self) -> None:
        ustaw_tekst_ladowania(self._przycisk_upo, True, "Pobierz UPO", "Pobieranie...")

        def zadanie():
            return api_client.pobierz_upo_faktury(self._faktura_id)

        def sukces(tresc: bytes) -> None:
            ustaw_tekst_ladowania(self._przycisk_upo, False, "Pobierz UPO")
            numer_bezpieczny = self._faktura["numer"].replace("/", "_")
            sciezka = filedialog.asksaveasfilename(
                parent=self,
                title="Zapisz UPO",
                defaultextension=".xml",
                initialfile=f"upo_{numer_bezpieczny}.xml",
                filetypes=[("Plik XML", "*.xml")],
            )
            if not sciezka:
                return
            try:
                with open(sciezka, "wb") as plik:
                    plik.write(tresc)
            except OSError as e:
                komunikat_bledu(self, f"Nie udało się zapisać pliku: {e}")
                return
            if potwierdz(
                self,
                f"Zapisano plik:\n{sciezka}\n\nOtworzyć go teraz?",
                tytul="Zapisano",
                tekst_tak="Otwórz",
                tekst_nie="Zamknij",
            ):
                os.startfile(sciezka)

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_upo, False, "Pobierz UPO")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _edytuj(self) -> None:
        FormularzFaktury(self, on_zapisano=self._po_edycji, faktura=self._faktura)

    def _po_edycji(self) -> None:
        self._on_zmiana()
        self.destroy()
