import os
from tkinter import filedialog
from typing import Callable

import customtkinter as ctk

from gui import api_client, formatowanie, styl
from gui.drukowanie import drukuj_pdf
from gui.watki import uruchom_w_tle
from gui.geometria import uklad_szczegolow, zawijaj_pasek
from gui.widgets_pomocnicze import (
    komunikat_bledu,
    pokaz_toast,
    potwierdz,
    ustaw_tekst_ladowania,
)
from gui.windows.baza_formularza import OknoFormularza
from gui.windows.formularz_pz_z_zamowienia import FormularzPzZZamowienia
from gui.windows.formularz_wysylki_email import FormularzWysylkiEmail
from gui.windows.formularz_zamowienia_do_dostawcy import FormularzZamowieniaDoDostawcy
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

KOLUMNY_HISTORII = [
    ("utworzono", "Data", 2),
    ("rodzaj_zdarzenia", "Zdarzenie", 2),
    ("opis", "Opis", 5),
    ("wykonawca", "Wykonał", 2),
]

ETYKIETY_STAWEK_VAT = {"23": "23%", "8": "8%", "5": "5%", "0": "0%", "zw": "zw."}

# Mirror app/services/zamowienia_do_dostawcy.py:DOZWOLONE_PRZEJSCIA_STATUSU
# (zduplikowane w GUI, osobny proces - ten sam wzorzec co szczegoly_oferty.py).
PRZEJSCIA_DOZWOLONE_Z_GUI = {
    "robocze": {"wyslane", "anulowane"},
    "wyslane": {"zrealizowane", "anulowane"},
    "zrealizowane": set(),
    "anulowane": set(),
}

# Generowanie PZ ma sens dopiero, gdy zamowienie zostalo faktycznie wyslane do
# dostawcy (nie na etapie roboczym) - mirror decyzji "wystaw fakture tylko z
# zaakceptowanej oferty" z Fazy 24.
STATUSY_Z_MOZLIWYM_PZ = {"wyslane", "zrealizowane"}


class SzczegolyZamowieniaDoDostawcy(OknoFormularza):
    def __init__(
        self,
        master,
        zamowienie_id: int,
        nazwa_dostawcy: str | None = None,
        on_zmiana: Callable[[], None] | None = None,
    ):
        super().__init__(master)
        self.title("Szczegóły zamówienia do dostawcy")
        self.geometry("960x700")

        self._zamowienie_id = zamowienie_id
        self._zamowienie: dict | None = None
        self._historia_zmian: list[dict] = []
        self._nazwa_dostawcy = nazwa_dostawcy
        self._on_zmiana = on_zmiana or (lambda: None)

        self._etykieta_ladowania = ctk.CTkLabel(
            self,
            text="Ładowanie...",
            font=styl.CZCIONKA_TRESC,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
        )
        self._etykieta_ladowania.pack(expand=True)

        self._zaladuj(zamowienie_id)

    def _zaladuj(self, zamowienie_id: int) -> None:
        def zadanie():
            zamowienie = api_client.pobierz_zamowienie_do_dostawcy(zamowienie_id)
            nazwa_dostawcy = self._nazwa_dostawcy
            if nazwa_dostawcy is None:
                dostawca = api_client.pobierz_klienta(zamowienie["dostawca_id"])
                nazwa_dostawcy = dostawca["nazwa"]
            try:
                historia_zmian = api_client.pobierz_historie_zmian(
                    "zamowienie_do_dostawcy", zamowienie_id
                )
            except api_client.ApiError:
                historia_zmian = []
            return zamowienie, nazwa_dostawcy, historia_zmian

        def sukces(wynik) -> None:
            zamowienie, nazwa_dostawcy, historia_zmian = wynik
            self._zamowienie = zamowienie
            self._nazwa_dostawcy = nazwa_dostawcy
            self._historia_zmian = historia_zmian
            self._etykieta_ladowania.destroy()
            self._zbuduj_widok(zamowienie)

        def blad(e: api_client.ApiError) -> None:
            komunikat_bledu(self, e.komunikat)
            self.destroy()

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _zbuduj_widok(self, zamowienie: dict) -> None:
        tresc, stopka = uklad_szczegolow(self)
        tresc.grid_rowconfigure(2, weight=1)

        naglowek = ctk.CTkFrame(
            tresc, **styl.KARTA
        )
        naglowek.grid(
            row=0, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=styl.ODSTEP_DUZY
        )

        ctk.CTkLabel(
            naglowek,
            text=f"Zamówienie do dostawcy — {zamowienie['numer']}",
            font=styl.NAGLOWEK_2,
            text_color=styl.KOLOR_TEKST_GLOWNY,
        ).pack(anchor="w", padx=styl.ODSTEP_SREDNI, pady=(styl.ODSTEP_SREDNI, styl.ODSTEP_MALY))

        waluta_tekst = zamowienie["waluta"]
        if zamowienie["waluta"] != "PLN":
            waluta_tekst += f" (kurs {zamowienie['kurs_waluty']})"

        wiersze_info = [
            ("Dostawca", self._nazwa_dostawcy or f"#{zamowienie['dostawca_id']}", None),
            (
                "Status",
                formatowanie.formatuj_status_zdd(zamowienie["status"]),
                formatowanie.kolor_statusu_zdd(zamowienie["status"]),
            ),
            ("Data wystawienia", formatowanie.formatuj_date(zamowienie["data_wystawienia"]), None),
            ("Termin realizacji", formatowanie.formatuj_date(zamowienie["termin_realizacji"]), None),
            ("Waluta", waluta_tekst, None),
        ]
        if zamowienie.get("miejsce_dostawy"):
            wiersze_info.append(("Miejsce dostawy", zamowienie["miejsce_dostawy"], None))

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
                p["cena_netto_grosze"], zamowienie["waluta"]
            ),
            "stawka_vat": lambda p: ETYKIETY_STAWEK_VAT.get(p["stawka_vat"], p["stawka_vat"]),
            "wartosc_netto_grosze": lambda p: formatowanie.formatuj_kwote(
                p["wartosc_netto_grosze"], zamowienie["waluta"]
            ),
            "wartosc_vat_grosze": lambda p: formatowanie.formatuj_kwote(
                p["wartosc_vat_grosze"], zamowienie["waluta"]
            ),
            "wartosc_brutto_grosze": lambda p: formatowanie.formatuj_kwote(
                p["wartosc_brutto_grosze"], zamowienie["waluta"]
            ),
        }
        tabela_pozycji.ustaw_dane(zamowienie["pozycje"], formatery=formatery)

        podsumowanie = ctk.CTkFrame(
            tresc, **styl.KARTA
        )
        podsumowanie.grid(
            row=3, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_SREDNI)
        )
        for etykieta, wartosc_grosze in [
            ("Razem netto", zamowienie["suma_netto_grosze"]),
            ("Razem VAT", zamowienie["suma_vat_grosze"]),
            ("Razem brutto", zamowienie["suma_brutto_grosze"]),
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
                text=formatowanie.formatuj_kwote(wartosc_grosze, zamowienie["waluta"]),
                font=styl.CZCIONKA_TRESC_POGRUBIONA,
                text_color=styl.KOLOR_TEKST_GLOWNY,
            ).pack(side="right")
        ctk.CTkFrame(podsumowanie, fg_color="transparent", width=1, height=styl.ODSTEP_MALY).pack(pady=(0, 1))

        pasek_akcji = ctk.CTkFrame(stopka, fg_color="transparent")
        pasek_akcji.grid(
            row=4, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_MALY)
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

        if zamowienie["status"] == "robocze":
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
            ).pack(side="left", padx=(0, styl.ODSTEP_MALY))

        przejscia_mozliwe = PRZEJSCIA_DOZWOLONE_Z_GUI.get(zamowienie["status"], set())
        if "wyslane" in przejscia_mozliwe:
            ctk.CTkButton(
                pasek_akcji,
                text="Oznacz jako wysłane",
                font=styl.CZCIONKA_TRESC,
                fg_color="transparent",
                border_width=1,
                border_color=styl.KOLOR_OBRAMOWANIE,
                text_color=styl.KOLOR_TEKST_GLOWNY,
                hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                command=lambda: self._zmien_status("wyslane"),
            ).pack(side="left", padx=(0, styl.ODSTEP_MALY))
        if "zrealizowane" in przejscia_mozliwe:
            ctk.CTkButton(
                pasek_akcji,
                text="Oznacz jako zrealizowane",
                font=styl.CZCIONKA_TRESC,
                fg_color="transparent",
                border_width=1,
                border_color=styl.KOLOR_OBRAMOWANIE,
                text_color=styl.KOLOR_SUKCES,
                hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                command=lambda: self._zmien_status("zrealizowane"),
            ).pack(side="left", padx=(0, styl.ODSTEP_MALY))
        if "anulowane" in przejscia_mozliwe:
            ctk.CTkButton(
                pasek_akcji,
                text="Anuluj zamówienie",
                font=styl.CZCIONKA_TRESC,
                fg_color="transparent",
                border_width=1,
                border_color=styl.KOLOR_OBRAMOWANIE,
                text_color=styl.KOLOR_BLAD,
                hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                command=lambda: self._zmien_status("anulowane"),
            ).pack(side="left")

        if zamowienie["status"] in STATUSY_Z_MOZLIWYM_PZ:
            pasek_pz = ctk.CTkFrame(stopka, fg_color="transparent")
            pasek_pz.grid(
                row=5, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_DUZY)
            )
            if zamowienie.get("dokument_wygenerowany_id"):
                ctk.CTkButton(
                    pasek_pz,
                    text="PZ już wygenerowane",
                    font=styl.CZCIONKA_TRESC,
                    fg_color="transparent",
                    border_width=1,
                    border_color=styl.KOLOR_OBRAMOWANIE,
                    text_color=styl.KOLOR_TEKST_GLOWNY,
                    hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                    command=self._otworz_pz_istniejace,
                ).pack(side="left")
            else:
                self._przycisk_wygeneruj_pz = ctk.CTkButton(
                    pasek_pz,
                    text="Wygeneruj PZ z tego zamówienia",
                    font=styl.CZCIONKA_TRESC,
                    fg_color="transparent",
                    border_width=1,
                    border_color=styl.KOLOR_OBRAMOWANIE,
                    text_color=styl.KOLOR_TEKST_GLOWNY,
                    hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                    command=self._wygeneruj_pz,
                )
                self._przycisk_wygeneruj_pz.pack(side="left")
            zawijaj_pasek(pasek_pz)

        ctk.CTkLabel(
            tresc,
            text="Historia zmian",
            font=styl.NAGLOWEK_2,
            text_color=styl.KOLOR_TEKST_GLOWNY,
        ).grid(row=6, column=0, sticky="w", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_MALY))

        tabela_historii = Tabela(tresc, kolumny=KOLUMNY_HISTORII, height=150)
        tabela_historii.grid(
            row=7, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_DUZY)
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

    def _pobierz_pdf(self) -> None:
        ustaw_tekst_ladowania(self._przycisk_pdf, True, "Pobierz PDF", "Generowanie PDF...")

        def zadanie():
            return api_client.pobierz_pdf_zamowienia_do_dostawcy(self._zamowienie_id)

        def sukces(tresc: bytes) -> None:
            ustaw_tekst_ladowania(self._przycisk_pdf, False, "Pobierz PDF")
            numer_bezpieczny = self._zamowienie["numer"].replace("/", "_")
            sciezka = filedialog.asksaveasfilename(
                parent=self,
                title="Zapisz zamówienie jako PDF",
                defaultextension=".pdf",
                initialfile=f"zdd_{numer_bezpieczny}.pdf",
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
            tresc = api_client.pobierz_pdf_zamowienia_do_dostawcy(self._zamowienie_id)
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
                dostawca = api_client.pobierz_klienta(self._zamowienie["dostawca_id"])
                return dostawca.get("email")
            except api_client.ApiError:
                return None

        def sukces(adres_domyslny: str | None) -> None:
            ustaw_tekst_ladowania(self._przycisk_email, False, "Wyślij mailem")
            FormularzWysylkiEmail(
                self,
                tytul_dokumentu=f"Zamówienie {self._zamowienie['numer']}",
                adres_domyslny=adres_domyslny,
                zadanie_wysylki=lambda adres: api_client.wyslij_zamowienie_email(
                    self._zamowienie_id, adres
                ),
            )

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_email, False, "Wyślij mailem")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _zmien_status(self, nowy_status: str) -> None:
        etykieta = formatowanie.formatuj_status_zdd(nowy_status)
        if not potwierdz(
            self,
            f"Oznaczyć zamówienie {self._zamowienie['numer']} jako „{etykieta}”?",
            tytul="Potwierdzenie",
        ):
            return

        def zadanie():
            return api_client.zmien_status_zamowienia_do_dostawcy(self._zamowienie_id, nowy_status)

        def sukces(_wynik: dict) -> None:
            self._przeladuj()

        def blad(e: api_client.ApiError) -> None:
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _wygeneruj_pz(self) -> None:
        ustaw_tekst_ladowania(
            self._przycisk_wygeneruj_pz, True, "Wygeneruj PZ z tego zamówienia", "Wczytywanie..."
        )

        def zadanie():
            return api_client.pobierz_produkty(tylko_aktywne=True, limit=200)

        def sukces(produkty: list[dict]) -> None:
            ustaw_tekst_ladowania(
                self._przycisk_wygeneruj_pz, False, "Wygeneruj PZ z tego zamówienia"
            )
            produkty_magazynowe = [p for p in produkty if p["jest_magazynowy"]]
            master = self.master
            FormularzPzZZamowienia(
                self,
                zamowienie=self._zamowienie,
                produkty_magazynowe=produkty_magazynowe,
                on_zapisano=self._po_wygenerowaniu_pz,
            )

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(
                self._przycisk_wygeneruj_pz, False, "Wygeneruj PZ z tego zamówienia"
            )
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _po_wygenerowaniu_pz(self) -> None:
        self._przeladuj()

    def _otworz_pz_istniejace(self) -> None:
        SzczegolyDokumentuMagazynowego(self, dokument_id=self._zamowienie["dokument_wygenerowany_id"])

    def _przeladuj(self) -> None:
        zamowienie_id = self._zamowienie_id
        nazwa_dostawcy = self._nazwa_dostawcy
        on_zmiana = self._on_zmiana
        master = self.master
        on_zmiana()
        self.destroy()
        SzczegolyZamowieniaDoDostawcy(
            master, zamowienie_id=zamowienie_id, nazwa_dostawcy=nazwa_dostawcy, on_zmiana=on_zmiana
        )

    def _edytuj(self) -> None:
        FormularzZamowieniaDoDostawcy(self, on_zapisano=self._po_edycji, zamowienie=self._zamowienie)

    def _po_edycji(self) -> None:
        self._on_zmiana()
        self.destroy()
