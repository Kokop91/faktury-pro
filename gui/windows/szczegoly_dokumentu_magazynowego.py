import os
from tkinter import filedialog
from typing import Callable

import customtkinter as ctk

from gui import api_client, formatowanie, styl
from gui.drukowanie import drukuj_pdf
from gui.watki import uruchom_w_tle
from gui.geometria import uklad_szczegolow
from gui.widgets_pomocnicze import (
    komunikat_bledu,
    pokaz_toast,
    potwierdz,
    ustaw_tekst_ladowania,
)
from gui.windows.baza_formularza import OknoFormularza
from gui.windows.formularz_dokumentu_magazynowego import FormularzDokumentuMagazynowego
from gui.windows.formularz_wysylki_email import FormularzWysylkiEmail
from gui.windows.tabela import Tabela

KOLUMNY_POZYCJI = [
    ("produkt", "Produkt", 3),
    ("ilosc", "Ilość", 1),
    ("cena_zakupu", "Cena zakupu netto", 2),
    ("notatka", "Notatka", 3),
]

KOLUMNY_HISTORII = [
    ("utworzono", "Data", 2),
    ("rodzaj_zdarzenia", "Zdarzenie", 2),
    ("opis", "Opis", 5),
    ("wykonawca", "Wykonał", 2),
]


class SzczegolyDokumentuMagazynowego(OknoFormularza):
    """Faza 27 - edycja i zatwierdzanie dostepne WYLACZNIE dla dokumentow w
    statusie 'roboczy' (patrz app/services/magazyn_service.py:_wymagaj_roboczego) -
    dla juz zatwierdzonych dokument pozostaje czysto do odczytu, jak przed
    ta faza."""

    def __init__(
        self,
        master,
        dokument_id: int,
        on_zmieniono: Callable[[], None] | None = None,
    ):
        super().__init__(master)
        self.title("Szczegóły dokumentu magazynowego")
        self.geometry("700x640")

        self._dokument_id = dokument_id
        self._on_zmieniono = on_zmieniono
        self._dokument: dict | None = None
        self._historia_zmian: list[dict] = []

        self._etykieta_ladowania = ctk.CTkLabel(
            self,
            text="Ładowanie...",
            font=styl.CZCIONKA_TRESC,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
        )
        self._etykieta_ladowania.pack(expand=True)

        self._zaladuj(dokument_id)

    def _zaladuj(self, dokument_id: int, odswiezenie: bool = False) -> None:
        def zadanie():
            dokument = api_client.pobierz_dokument_magazynowy(dokument_id)
            magazyny = api_client.pobierz_magazyny(tylko_aktywne=False, limit=200)
            produkty = api_client.pobierz_produkty(tylko_aktywne=False, limit=200)
            faktura_numer = None
            if dokument.get("faktura_powiazana_id"):
                faktura = api_client.pobierz_fakture(dokument["faktura_powiazana_id"])
                faktura_numer = faktura["numer"]
            kontrahent_nazwa = None
            kontrahent_email = None
            if dokument.get("kontrahent_id"):
                kontrahent = api_client.pobierz_klienta(dokument["kontrahent_id"])
                kontrahent_nazwa = kontrahent["nazwa"]
                kontrahent_email = kontrahent.get("email")
            try:
                historia_zmian = api_client.pobierz_historie_zmian(
                    "dokument_magazynowy", dokument_id
                )
            except api_client.ApiError:
                historia_zmian = []
            return (
                dokument, magazyny, produkty, faktura_numer, kontrahent_nazwa,
                kontrahent_email, historia_zmian,
            )

        def sukces(wynik) -> None:
            (
                dokument, magazyny, produkty, faktura_numer, kontrahent_nazwa,
                kontrahent_email, historia_zmian,
            ) = wynik
            self._historia_zmian = historia_zmian
            self._kontrahent_email = kontrahent_email
            if odswiezenie:
                for dziecko in self.winfo_children():
                    dziecko.destroy()
            else:
                self._etykieta_ladowania.destroy()
            self._zbuduj_widok(dokument, magazyny, produkty, faktura_numer, kontrahent_nazwa)

        def blad(e: api_client.ApiError) -> None:
            komunikat_bledu(self, e.komunikat)
            if not odswiezenie:
                self.destroy()

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _zbuduj_widok(
        self,
        dokument: dict,
        magazyny: list[dict],
        produkty: list[dict],
        faktura_numer: str | None,
        kontrahent_nazwa: str | None = None,
    ) -> None:
        tresc, _stopka = uklad_szczegolow(self)
        self._dokument = dokument
        tresc.grid_rowconfigure(2, weight=1)

        magazyny_wg_id = {m["id"]: m["nazwa"] for m in magazyny}
        produkty_wg_id = {p["id"]: p for p in produkty}

        naglowek = ctk.CTkFrame(
            tresc, **styl.KARTA
        )
        naglowek.grid(
            row=0, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(styl.ODSTEP_DUZY, 0)
        )

        wiersz_tytulu = ctk.CTkFrame(naglowek, fg_color="transparent")
        wiersz_tytulu.pack(
            fill="x", padx=styl.ODSTEP_SREDNI, pady=(styl.ODSTEP_SREDNI, styl.ODSTEP_MALY)
        )
        tytul_tekst = (
            f"{formatowanie.formatuj_typ_dokumentu_magazynowego(dokument['typ'])} "
            f"— {dokument['numer']}"
        )
        ctk.CTkLabel(
            wiersz_tytulu,
            text=tytul_tekst,
            font=styl.NAGLOWEK_2,
            text_color=styl.KOLOR_TEKST_GLOWNY,
        ).pack(side="left")
        ctk.CTkLabel(
            wiersz_tytulu,
            text=formatowanie.formatuj_status_dokumentu_magazynowego(dokument["status"]),
            font=styl.CZCIONKA_ETYKIETA,
            text_color=formatowanie.kolor_statusu_dokumentu_magazynowego(dokument["status"]),
        ).pack(side="left", padx=(styl.ODSTEP_SREDNI, 0))

        wiersze_info = [
            ("Data dokumentu", formatowanie.formatuj_date(dokument["data_dokumentu"])),
        ]
        if dokument.get("magazyn_zrodlowy_id"):
            wiersze_info.append(
                ("Magazyn źródłowy", magazyny_wg_id.get(dokument["magazyn_zrodlowy_id"], "—"))
            )
        if dokument.get("magazyn_docelowy_id"):
            wiersze_info.append(
                ("Magazyn docelowy", magazyny_wg_id.get(dokument["magazyn_docelowy_id"], "—"))
            )
        if faktura_numer:
            wiersze_info.append(("Powiązana faktura", faktura_numer))
        elif dokument.get("numer_faktury_tekst"):
            # Numer wpisany przez uzytkownika, ktory nie zostal dopasowany do
            # zadnej faktury w systemie (patrz app/models/dokument_magazynowy.py)
            # - pokazany jako zwykly tekst, wyraznie odroznialny od prawdziwego
            # powiazania powyzej.
            wiersze_info.append(
                ("Numer faktury (poza systemem)", dokument["numer_faktury_tekst"])
            )
        if kontrahent_nazwa:
            wiersze_info.append(("Kontrahent", kontrahent_nazwa))
        if dokument.get("budowa"):
            wiersze_info.append(("Budowa", dokument["budowa"]["nazwa"]))
        if dokument.get("uwagi"):
            wiersze_info.append(("Uwagi", dokument["uwagi"]))

        for etykieta, wartosc in wiersze_info:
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
                font=styl.CZCIONKA_TRESC,
                text_color=styl.KOLOR_TEKST_GLOWNY,
                anchor="w",
            ).pack(side="left")
        ctk.CTkFrame(naglowek, fg_color="transparent", width=1, height=styl.ODSTEP_MALY).pack(pady=(0, 1))

        pasek_akcji = ctk.CTkFrame(naglowek, fg_color="transparent")
        pasek_akcji.pack(
            fill="x", padx=styl.ODSTEP_SREDNI, pady=(0, styl.ODSTEP_SREDNI)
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

        # Wysylka mailem (Faza 31) - tylko PZ/WZ maja zewnetrznego kontrahenta
        # (patrz app/models/dokument_magazynowy.py:kontrahent_id) - dla PW/RW/MM
        # nie ma komu wyslac, wiec przycisk w ogole sie nie pojawia.
        if dokument.get("kontrahent_id"):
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

        if dokument["status"] == "roboczy":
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
            self._przycisk_zatwierdz = ctk.CTkButton(
                pasek_akcji,
                text="Zatwierdź",
                font=styl.CZCIONKA_TRESC,
                fg_color=styl.KOLOR_AKCENT,
                hover_color=styl.KOLOR_AKCENT_HOVER,
                command=self._zatwierdz,
            )
            self._przycisk_zatwierdz.pack(side="left")

        ctk.CTkLabel(
            tresc,
            text="Pozycje",
            font=styl.NAGLOWEK_2,
            text_color=styl.KOLOR_TEKST_GLOWNY,
        ).grid(row=1, column=0, sticky="w", padx=styl.ODSTEP_DUZY, pady=(styl.ODSTEP_DUZY, 0))

        tabela = Tabela(tresc, kolumny=KOLUMNY_POZYCJI)
        tabela.grid(
            row=2,
            column=0,
            sticky="nsew",
            padx=styl.ODSTEP_DUZY,
            pady=(styl.ODSTEP_MALY, styl.ODSTEP_DUZY),
        )
        formatery = {
            "produkt": lambda p: (
                produkty_wg_id[p["produkt_id"]]["nazwa"]
                if p["produkt_id"] in produkty_wg_id
                else f"#{p['produkt_id']}"
            ),
            "ilosc": lambda p: formatowanie.formatuj_ilosc(
                p["ilosc"],
                produkty_wg_id.get(p["produkt_id"], {}).get("jednostka_miary"),
            ),
            "cena_zakupu": lambda p: (
                formatowanie.formatuj_kwote(p["cena_zakupu_netto_grosze"])
                if p.get("cena_zakupu_netto_grosze") is not None
                else "—"
            ),
            "notatka": lambda p: p.get("notatka") or "",
        }
        tabela.ustaw_dane(dokument["pozycje"], formatery=formatery)

        ctk.CTkLabel(
            tresc,
            text="Historia zmian",
            font=styl.NAGLOWEK_2,
            text_color=styl.KOLOR_TEKST_GLOWNY,
        ).grid(row=3, column=0, sticky="w", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_MALY))

        tabela_historii = Tabela(tresc, kolumny=KOLUMNY_HISTORII, height=150)
        tabela_historii.grid(
            row=4, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_DUZY)
        )
        formatery_historii = {
            "utworzono": lambda w: formatowanie.formatuj_data_czas(w["utworzono"]),
            "rodzaj_zdarzenia": lambda w: formatowanie.formatuj_rodzaj_zdarzenia_historii(
                w["rodzaj_zdarzenia"]
            ),
            "wykonawca": lambda w: w.get("wykonawca") or "—",
        }
        tabela_historii.ustaw_dane(self._historia_zmian, formatery=formatery_historii)

    # -- akcje (Faza 27) --------------------------------------------------

    def _pobierz_pdf(self) -> None:
        ustaw_tekst_ladowania(self._przycisk_pdf, True, "Pobierz PDF", "Generowanie PDF...")

        def zadanie():
            return api_client.pobierz_pdf_dokumentu_magazynowego(self._dokument_id)

        def sukces(tresc: bytes) -> None:
            ustaw_tekst_ladowania(self._przycisk_pdf, False, "Pobierz PDF")
            numer_bezpieczny = self._dokument["numer"].replace("/", "_")
            sciezka = filedialog.asksaveasfilename(
                parent=self,
                title="Zapisz dokument jako PDF",
                defaultextension=".pdf",
                initialfile=f"dokument_{numer_bezpieczny}.pdf",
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
            tresc = api_client.pobierz_pdf_dokumentu_magazynowego(self._dokument_id)
            drukuj_pdf(tresc)

        def sukces(_wynik) -> None:
            ustaw_tekst_ladowania(self._przycisk_drukuj, False, "Drukuj")
            pokaz_toast(self, "Dokument wysłany do druku.", typ="sukces")

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_drukuj, False, "Drukuj")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _wyslij_email(self) -> None:
        # Adres kontrahenta jest juz zaladowany w _zaladuj (self._kontrahent_email) -
        # w odroznieniu od faktury/oferty, tu nie trzeba dodatkowego zapytania.
        FormularzWysylkiEmail(
            self,
            tytul_dokumentu=f"Dokument {self._dokument['numer']}",
            adres_domyslny=self._kontrahent_email,
            zadanie_wysylki=lambda adres: api_client.wyslij_dokument_magazynowy_email(
                self._dokument_id, adres
            ),
        )

    def _edytuj(self) -> None:
        FormularzDokumentuMagazynowego(
            self, on_zapisano=self._po_zapisie_edycji, dokument=self._dokument
        )

    def _po_zapisie_edycji(self) -> None:
        self._zaladuj(self._dokument_id, odswiezenie=True)
        if self._on_zmieniono:
            self._on_zmieniono()

    def _zatwierdz(self) -> None:
        if not potwierdz(
            self,
            f"Zatwierdzić dokument {self._dokument['numer']}? Po zatwierdzeniu "
            "nie będzie już można go edytować.",
            tytul="Zatwierdź dokument",
            tekst_tak="Zatwierdź",
        ):
            return

        ustaw_tekst_ladowania(self._przycisk_zatwierdz, True, "Zatwierdź")

        def zadanie():
            return api_client.zatwierdz_dokument_magazynowy(self._dokument_id)

        def sukces(_wynik: dict) -> None:
            pokaz_toast(self, f"Dokument {self._dokument['numer']} zatwierdzony.")
            self._zaladuj(self._dokument_id, odswiezenie=True)
            if self._on_zmieniono:
                self._on_zmieniono()

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_zatwierdz, False, "Zatwierdź")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)
