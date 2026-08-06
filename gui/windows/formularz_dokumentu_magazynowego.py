from datetime import date
from typing import Callable

import customtkinter as ctk

from gui import api_client, formatowanie, ikony, styl
from gui.watki import uruchom_w_tle
from gui.widgets_pomocnicze import (
    Banner,
    komunikat_bledu,
    komunikat_ostrzezenie,
    odswiez_obszar_przewijania,
    pokaz_toast,
    ustaw_tekst_ladowania,
)
from gui.windows.baza_formularza import OknoFormularza
from gui.windows.wiersz_pozycji_magazynowej import WierszPozycjiMagazynowej
from gui.windows.wybor_budowy import WyborBudowy

TYPY_KOLEJNOSC = formatowanie.KOLEJNOSC_TYPOW_DOKUMENTU_MAGAZYNOWEGO
_ETYKIETY_TYPOW = [
    formatowanie.ETYKIETY_TYPU_DOKUMENTU_MAGAZYNOWEGO[t] for t in TYPY_KOLEJNOSC
]
_KLUCZE_WG_ETYKIETY_TYPU = {
    formatowanie.ETYKIETY_TYPU_DOKUMENTU_MAGAZYNOWEGO[t]: t for t in TYPY_KOLEJNOSC
}


class FormularzDokumentuMagazynowego(OknoFormularza):
    def __init__(self, master, on_zapisano: Callable[[], None], dokument: dict | None = None):
        """`dokument` (Faza 27) - gdy podany, formularz dziala w trybie edycji
        istniejacego dokumentu (musi byc w statusie 'roboczy' - wywolujacy
        odpowiada za to, zeby przycisk otwierajacy ten formularz byl dostepny
        tylko wtedy, backend i tak odrzuci probe edycji zatwierdzonego). Typ
        dokumentu i magazyn(y) sa wtedy niezmienne (patrz
        DokumentMagazynowyUpdate) - pola sa zablokowane, nie ukryte, zeby
        uzytkownik nadal widzial kontekst edytowanego dokumentu."""
        super().__init__(master)
        self._dokument_edytowany = dokument
        self.title(
            f"Edytuj dokument {dokument['numer']}" if dokument else "Nowy dokument magazynowy"
        )
        self.geometry("700x760")

        self._on_zapisano = on_zapisano
        self._magazyny: list[dict] = []
        self._produkty_magazynowe: list[dict] = []
        self._faktury: list[dict] = []
        self._id_faktury_wg_numeru: dict[str, int] = {}
        self._wiersze_pozycji: list[WierszPozycjiMagazynowej] = []
        # Ustawiane w _zbierz_i_zwaliduj(), gdy numer faktury zostal wpisany, ale
        # nie dopasowany do zadnej faktury w systemie - pole jest "opcjonalne,
        # informacyjne", wiec to tylko LAGODNE ostrzezenie, nigdy blokada zapisu
        # (patrz tam po pelne uzasadnienie).
        self._ostrzezenie_faktury: str | None = None

        self._etykieta_ladowania = ctk.CTkLabel(
            self,
            text="Ładowanie...",
            font=styl.CZCIONKA_TRESC,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
        )
        self._etykieta_ladowania.pack(expand=True)

        uruchom_w_tle(self, self._wczytaj_dane_wstepne, self._po_wczytaniu, self._blad_wczytania)

    # -- ladowanie danych poczatkowych --------------------------------------------------

    def _wczytaj_dane_wstepne(self):
        magazyny = api_client.pobierz_magazyny(tylko_aktywne=True, limit=200)
        produkty = api_client.pobierz_produkty(tylko_aktywne=True, limit=200)
        faktury = api_client.pobierz_faktury(limit=200)
        # Bez filtra typ_kontrahenta - to samo pole obsluguje odbiorce (WZ) i
        # dostawce (PZ), a typ dokumentu moze sie zmienic w trakcie
        # wypelniania formularza (patrz _na_zmiane_typu) - prostszy jeden
        # wspolny dropdown niz dwie dynamicznie przelaczane listy.
        klienci = api_client.pobierz_klientow(tylko_aktywni=True, limit=200)
        return magazyny, produkty, faktury, klienci

    def _blad_wczytania(self, e: api_client.ApiError) -> None:
        komunikat_bledu(self, e.komunikat)
        self.destroy()

    def _po_wczytaniu(self, wynik) -> None:
        magazyny, produkty, faktury, klienci = wynik
        self._magazyny = magazyny
        # Tylko towary magazynowe - uslugi nigdy nie wystepuja w dokumentach
        # magazynowych (CLAUDE.md, regula 5).
        self._produkty_magazynowe = [p for p in produkty if p["jest_magazynowy"]]
        self._faktury = faktury
        self._id_faktury_wg_numeru = {f["numer"]: f["id"] for f in faktury}
        self._klienci = klienci
        self._etykieta_ladowania.destroy()
        self._zbuduj_formularz()

    # -- pomocnicze --------------------------------------------------

    def _pole(self, master, wiersz: int, etykieta_tekst: str, widget_fabryka):
        ramka = ctk.CTkFrame(master, fg_color="transparent")
        ramka.grid(
            row=wiersz, column=0, sticky="ew", padx=styl.ODSTEP_MALY, pady=(0, styl.ODSTEP_SREDNI)
        )
        ctk.CTkLabel(
            ramka,
            text=etykieta_tekst,
            font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
            anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        widget = widget_fabryka(ramka)
        widget.pack(fill="x")
        return ramka, widget

    # -- budowa formularza --------------------------------------------------

    def _zbuduj_formularz(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._banner = Banner(self)
        self._banner.ustaw_geometrie(
            lambda: self._banner.grid(
                row=0, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=(styl.ODSTEP_DUZY, 0)
            )
        )

        przewijany = ctk.CTkScrollableFrame(self, fg_color="transparent")
        przewijany.grid(row=1, column=0, sticky="nsew", padx=styl.ODSTEP_DUZY, pady=(styl.ODSTEP_DUZY, 0))
        przewijany.grid_columnconfigure(0, weight=1)
        self._przewijany = przewijany

        dok = self._dokument_edytowany
        etykieta_typu_poczatkowa = (
            formatowanie.ETYKIETY_TYPU_DOKUMENTU_MAGAZYNOWEGO.get(dok["typ"], _ETYKIETY_TYPOW[0])
            if dok
            else _ETYKIETY_TYPOW[0]
        )
        self._var_typ = ctk.StringVar(value=etykieta_typu_poczatkowa)
        _ramka, pole_typ = self._pole(
            przewijany,
            0,
            "Typ dokumentu *",
            lambda m: ctk.CTkOptionMenu(
                m,
                values=_ETYKIETY_TYPOW,
                variable=self._var_typ,
                command=self._na_zmiane_typu,
                fg_color=styl.KOLOR_AKCENT,
                button_color=styl.KOLOR_AKCENT,
                button_hover_color=styl.KOLOR_AKCENT_HOVER,
                state="disabled" if dok else "normal",
            ),
        )

        _ramka, self._pole_data = self._pole(
            przewijany, 1, "Data dokumentu * (DD.MM.RRRR)",
            lambda m: ctk.CTkEntry(m, font=styl.CZCIONKA_TRESC),
        )
        self._pole_data.insert(
            0,
            formatowanie.formatuj_date(dok["data_dokumentu"] if dok else date.today()),
        )

        etykiety_magazynow = [m["nazwa"] for m in self._magazyny]
        self._id_magazynu_wg_etykiety = {m["nazwa"]: m["id"] for m in self._magazyny}
        nazwa_wg_id_magazynu = {m["id"]: m["nazwa"] for m in self._magazyny}

        wartosc_zrodlowy = (
            nazwa_wg_id_magazynu.get(dok["magazyn_zrodlowy_id"], "")
            if dok and dok.get("magazyn_zrodlowy_id")
            else (etykiety_magazynow[0] if etykiety_magazynow else "")
        )
        self._var_zrodlowy = ctk.StringVar(value=wartosc_zrodlowy)
        self._ramka_zrodlowy, _ = self._pole(
            przewijany,
            2,
            "Magazyn źródłowy *",
            lambda m: ctk.CTkOptionMenu(
                m,
                values=etykiety_magazynow or ["Brak magazynów"],
                variable=self._var_zrodlowy,
                fg_color=styl.KOLOR_AKCENT,
                button_color=styl.KOLOR_AKCENT,
                button_hover_color=styl.KOLOR_AKCENT_HOVER,
                state="disabled" if dok else "normal",
            ),
        )

        wartosc_docelowy = (
            nazwa_wg_id_magazynu.get(dok["magazyn_docelowy_id"], "")
            if dok and dok.get("magazyn_docelowy_id")
            else (etykiety_magazynow[0] if etykiety_magazynow else "")
        )
        self._var_docelowy = ctk.StringVar(value=wartosc_docelowy)
        self._ramka_docelowy, _ = self._pole(
            przewijany,
            3,
            "Magazyn docelowy *",
            lambda m: ctk.CTkOptionMenu(
                m,
                values=etykiety_magazynow or ["Brak magazynów"],
                variable=self._var_docelowy,
                fg_color=styl.KOLOR_AKCENT,
                button_color=styl.KOLOR_AKCENT,
                button_hover_color=styl.KOLOR_AKCENT_HOVER,
                state="disabled" if dok else "normal",
            ),
        )

        _ramka, self._pole_faktura = self._pole(
            przewijany,
            4,
            "Numer powiązanej faktury (opcjonalnie, informacyjnie)",
            lambda m: ctk.CTkEntry(m, font=styl.CZCIONKA_TRESC, placeholder_text="np. FV/2026/0001"),
        )
        if dok:
            # Niezmienne przy edycji (patrz DokumentMagazynowyUpdate) - pole
            # zablokowane, wypelnione dla kontekstu, jesli bylo ustawione.
            if dok.get("faktura_powiazana_id"):
                numer_wg_id_faktury = {f["id"]: f["numer"] for f in self._faktury}
                numer = numer_wg_id_faktury.get(dok["faktura_powiazana_id"])
                if numer:
                    self._pole_faktura.insert(0, numer)
            self._pole_faktura.configure(state="disabled")

        # Kontrahent (Faza 29) - odbiorca dla WZ, dostawca dla PZ (patrz
        # app/models/dokument_magazynowy.py) - widoczny tylko dla tych dwoch
        # typow (_na_zmiane_typu nizej), puste dla PW/RW/MM.
        etykiety_klientow = ["(brak)"] + [
            f"{k['nazwa']} (#{k['id']})" for k in self._klienci
        ]
        self._id_klienta_wg_etykiety = {
            f"{k['nazwa']} (#{k['id']})": k["id"] for k in self._klienci
        }
        etykieta_kontrahenta_poczatkowa = "(brak)"
        if dok and dok.get("kontrahent_id"):
            nazwa_wg_id_klienta = {k["id"]: k["nazwa"] for k in self._klienci}
            nazwa = nazwa_wg_id_klienta.get(dok["kontrahent_id"])
            if nazwa:
                etykieta_kontrahenta_poczatkowa = f"{nazwa} (#{dok['kontrahent_id']})"
        self._var_kontrahent = ctk.StringVar(value=etykieta_kontrahenta_poczatkowa)
        self._ramka_kontrahent, _ = self._pole(
            przewijany,
            5,
            "Kontrahent (odbiorca / dostawca)",
            lambda m: ctk.CTkOptionMenu(
                m,
                values=etykiety_klientow,
                variable=self._var_kontrahent,
                fg_color=styl.KOLOR_AKCENT,
                button_color=styl.KOLOR_AKCENT,
                button_hover_color=styl.KOLOR_AKCENT_HOVER,
            ),
        )

        # Budowa (Faza 29/31) - tylko na WZ.
        budowa_id_poczatkowy = dok.get("budowa_id") if dok else None
        budowa_nazwa_poczatkowa = (dok.get("budowa") or {}).get("nazwa") if dok else None
        self._ramka_budowa, self._pole_budowa = self._pole(
            przewijany, 6, "Budowa (opcjonalnie)",
            lambda m: WyborBudowy(
                m,
                wartosc_poczatkowa_id=budowa_id_poczatkowy,
                wartosc_poczatkowa_nazwa=budowa_nazwa_poczatkowa,
            ),
        )

        # Uwagi (Faza 29) - wszystkie typy.
        ramka_uwagi = ctk.CTkFrame(przewijany, fg_color="transparent")
        ramka_uwagi.grid(
            row=7, column=0, sticky="ew", padx=styl.ODSTEP_MALY, pady=(0, styl.ODSTEP_SREDNI)
        )
        ctk.CTkLabel(
            ramka_uwagi, text="Uwagi (opcjonalnie)", font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        self._pole_uwagi = ctk.CTkTextbox(ramka_uwagi, font=styl.CZCIONKA_TRESC, height=60)
        self._pole_uwagi.pack(fill="x")
        if dok and dok.get("uwagi"):
            self._pole_uwagi.insert("1.0", dok["uwagi"])

        # Pozycje
        ramka_pozycji = ctk.CTkFrame(przewijany, fg_color="transparent")
        ramka_pozycji.grid(
            row=8, column=0, sticky="ew", padx=styl.ODSTEP_MALY, pady=(0, styl.ODSTEP_SREDNI)
        )
        ramka_pozycji.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            ramka_pozycji, text="Pozycje", font=styl.NAGLOWEK_2, text_color=styl.KOLOR_TEKST_GLOWNY
        ).grid(row=0, column=0, sticky="w", pady=(0, styl.ODSTEP_MALY))
        self._kontener_wierszy = ctk.CTkFrame(ramka_pozycji, fg_color="transparent")
        self._kontener_wierszy.grid(row=1, column=0, sticky="ew")
        ctk.CTkButton(
            ramka_pozycji,
            text="Dodaj pozycję",
            image=ikony.ikona_adaptacyjna("plus"),
            compound="left",
            font=styl.CZCIONKA_TRESC,
            fg_color="transparent",
            border_width=1,
            border_color=styl.KOLOR_OBRAMOWANIE,
            text_color=styl.KOLOR_TEKST_GLOWNY,
            hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
            command=self._dodaj_wiersz_pozycji,
        ).grid(row=2, column=0, sticky="w", pady=(styl.ODSTEP_MALY, 0))

        # Przyciski akcji
        pasek_przyciskow = ctk.CTkFrame(self, fg_color="transparent")
        pasek_przyciskow.grid(row=2, column=0, sticky="ew", padx=styl.ODSTEP_DUZY, pady=styl.ODSTEP_DUZY)
        pasek_przyciskow.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkButton(
            pasek_przyciskow,
            text="Anuluj",
            fg_color="transparent",
            border_width=1,
            border_color=styl.KOLOR_OBRAMOWANIE,
            text_color=styl.KOLOR_TEKST_GLOWNY,
            hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
            command=self._zamknij_z_potwierdzeniem,
        ).grid(row=0, column=0, sticky="ew", padx=(0, styl.ODSTEP_MALY))
        self._przycisk_zapisz = ctk.CTkButton(
            pasek_przyciskow,
            text="Zapisz dokument",
            fg_color=styl.KOLOR_AKCENT,
            hover_color=styl.KOLOR_AKCENT_HOVER,
            command=self._zapisz,
        )
        self._przycisk_zapisz.grid(row=0, column=1, sticky="ew")
        self.ustaw_akcje_zapisu(self._zapisz, self._przycisk_zapisz)

        if dok:
            etykieta_wg_id_produktu = {
                p["id"]: f"{p['nazwa']} ({p['jednostka_miary']})"
                for p in self._produkty_magazynowe
            }
            for pozycja in dok["pozycje"]:
                self._dodaj_wiersz_pozycji(
                    produkt_wybrany=etykieta_wg_id_produktu.get(pozycja["produkt_id"]),
                    ilosc_poczatkowa=formatowanie.formatuj_ilosc(pozycja["ilosc"]),
                    cena_zakupu_poczatkowa_grosze=pozycja.get("cena_zakupu_netto_grosze"),
                )
        else:
            self._dodaj_wiersz_pozycji()
        self._na_zmiane_typu(self._var_typ.get())
        self.zapamietaj_stan_poczatkowy()

    # -- reakcje na zmiany --------------------------------------------------

    def _na_zmiane_typu(self, etykieta: str) -> None:
        typ = _KLUCZE_WG_ETYKIETY_TYPU.get(etykieta, "pz")
        wymaga_zrodlowy, wymaga_docelowy = formatowanie.WYMAGANE_MAGAZYNY_DOKUMENTU.get(
            typ, (False, False)
        )
        if wymaga_zrodlowy:
            self._ramka_zrodlowy.grid()
        else:
            self._ramka_zrodlowy.grid_remove()
        if wymaga_docelowy:
            self._ramka_docelowy.grid()
        else:
            self._ramka_docelowy.grid_remove()

        if typ in ("wz", "pz"):
            self._ramka_kontrahent.grid()
        else:
            self._ramka_kontrahent.grid_remove()
        if typ == "wz":
            self._ramka_budowa.grid()
        else:
            self._ramka_budowa.grid_remove()

    # -- pozycje --------------------------------------------------

    def _typ_biezacy(self) -> str:
        return _KLUCZE_WG_ETYKIETY_TYPU.get(self._var_typ.get(), "pz")

    def _dodaj_wiersz_pozycji(
        self,
        produkt_wybrany: str | None = None,
        ilosc_poczatkowa: str | None = None,
        cena_zakupu_poczatkowa_grosze: int | None = None,
    ) -> None:
        etykiety_produktow = [
            f"{p['nazwa']} ({p['jednostka_miary']})" for p in self._produkty_magazynowe
        ]
        id_wg_etykiety = {
            f"{p['nazwa']} ({p['jednostka_miary']})": p["id"]
            for p in self._produkty_magazynowe
        }
        wiersz = WierszPozycjiMagazynowej(
            self._kontener_wierszy,
            etykiety_produktow=etykiety_produktow,
            id_wg_etykiety=id_wg_etykiety,
            on_usun=self._usun_wiersz_pozycji,
            produkt_wybrany=produkt_wybrany,
            ilosc_poczatkowa=ilosc_poczatkowa,
            pokaz_cene_zakupu=(self._typ_biezacy() == "pz"),
            cena_zakupu_poczatkowa_grosze=cena_zakupu_poczatkowa_grosze,
        )
        wiersz.pack(fill="x", pady=(0, styl.ODSTEP_MALY))
        self._wiersze_pozycji.append(wiersz)
        odswiez_obszar_przewijania(self._przewijany)

    def _usun_wiersz_pozycji(self, wiersz: WierszPozycjiMagazynowej) -> None:
        wiersz.destroy()
        self._wiersze_pozycji.remove(wiersz)
        odswiez_obszar_przewijania(self._przewijany)

    # -- zapis --------------------------------------------------

    def _zbierz_i_zwaliduj(self) -> dict | None:
        bledy: list[str] = []

        typ = _KLUCZE_WG_ETYKIETY_TYPU.get(self._var_typ.get(), "pz")
        wymaga_zrodlowy, wymaga_docelowy = formatowanie.WYMAGANE_MAGAZYNY_DOKUMENTU.get(
            typ, (False, False)
        )

        try:
            data_dokumentu = formatowanie.parsuj_date_pl(self._pole_data.get())
        except ValueError as e:
            data_dokumentu = None
            bledy.append(f"Data dokumentu: {e}")

        magazyn_zrodlowy_id = None
        if wymaga_zrodlowy:
            magazyn_zrodlowy_id = self._id_magazynu_wg_etykiety.get(self._var_zrodlowy.get())
            if magazyn_zrodlowy_id is None:
                bledy.append("Wybierz magazyn źródłowy.")

        magazyn_docelowy_id = None
        if wymaga_docelowy:
            magazyn_docelowy_id = self._id_magazynu_wg_etykiety.get(self._var_docelowy.get())
            if magazyn_docelowy_id is None:
                bledy.append("Wybierz magazyn docelowy.")

        if (
            wymaga_zrodlowy
            and wymaga_docelowy
            and magazyn_zrodlowy_id is not None
            and magazyn_zrodlowy_id == magazyn_docelowy_id
        ):
            bledy.append("Magazyn źródłowy i docelowy muszą być różne.")

        faktura_powiazana_id = None
        numer_faktury_tekst = None
        self._ostrzezenie_faktury = None
        numer_faktury = self._pole_faktura.get().strip()
        if numer_faktury:
            faktura_powiazana_id = self._id_faktury_wg_numeru.get(numer_faktury)
            if faktura_powiazana_id is None:
                # Pole jest oznaczone jako "opcjonalnie, informacyjnie" - NIE
                # powinno wiec blokowac zapisu, gdy numer nie zostanie
                # dopasowany do zadnej faktury w systemie (uzytkownik moze
                # referencjonowac fakture spoza systemu - papierowa, z innego
                # okresu). Zapisywany jako zwykly tekst (numer_faktury_tekst),
                # z lagodnym ostrzezeniem pokazanym PO udanym zapisie (patrz
                # sukces() ponizej), zamiast twardego bledu w bannerze.
                numer_faktury_tekst = numer_faktury
                self._ostrzezenie_faktury = (
                    f"Nie znaleziono faktury o numerze „{numer_faktury}” w "
                    "systemie - zapisano jako informacyjny tekst, bez "
                    "powiązania z fakturą."
                )

        if not self._wiersze_pozycji:
            bledy.append("Dodaj co najmniej jedną pozycję.")
        pozycje_dane: list[dict] = []
        for indeks, wiersz in enumerate(self._wiersze_pozycji, start=1):
            try:
                pozycje_dane.append(wiersz.pobierz_dane())
            except ValueError as e:
                bledy.append(f"Pozycja {indeks}: {e}")

        if bledy:
            self._banner.pokaz("\n".join(bledy))
            return None
        self._banner.ukryj()

        kontrahent_id = None
        if typ in ("wz", "pz"):
            kontrahent_id = self._id_klienta_wg_etykiety.get(self._var_kontrahent.get())
        budowa_id = self._pole_budowa.pobierz_id() if typ == "wz" else None
        uwagi = self._pole_uwagi.get("1.0", "end").strip()

        if self._dokument_edytowany:
            # DokumentMagazynowyUpdate - typ/magazyny/faktura sa niezmienne
            # (patrz konstruktor), wiec nie sa czescia payloadu edycji.
            dane_update: dict = {
                "data_dokumentu": data_dokumentu.isoformat(),
                "pozycje": pozycje_dane,
                "kontrahent_id": kontrahent_id,
                "budowa_id": budowa_id,
                "uwagi": uwagi or None,
            }
            return dane_update

        dane: dict = {
            "typ": typ,
            "data_dokumentu": data_dokumentu.isoformat(),
            "pozycje": pozycje_dane,
        }
        if magazyn_zrodlowy_id is not None:
            dane["magazyn_zrodlowy_id"] = magazyn_zrodlowy_id
        if magazyn_docelowy_id is not None:
            dane["magazyn_docelowy_id"] = magazyn_docelowy_id
        if faktura_powiazana_id is not None:
            dane["faktura_powiazana_id"] = faktura_powiazana_id
        elif numer_faktury_tekst is not None:
            dane["numer_faktury_tekst"] = numer_faktury_tekst
        if kontrahent_id is not None:
            dane["kontrahent_id"] = kontrahent_id
        if budowa_id is not None:
            dane["budowa_id"] = budowa_id
        if uwagi:
            dane["uwagi"] = uwagi
        return dane

    def _zapisz(self) -> None:
        dane = self._zbierz_i_zwaliduj()
        if dane is None:
            return

        ustaw_tekst_ladowania(self._przycisk_zapisz, True, "Zapisz dokument")

        def zadanie():
            if self._dokument_edytowany:
                return api_client.aktualizuj_dokument_magazynowy(
                    self._dokument_edytowany["id"], dane
                )
            return api_client.utworz_dokument_magazynowy(dane)

        def sukces(wynik: dict) -> None:
            master = self.master
            ostrzezenia = list(wynik.get("ostrzezenia") or [])
            if self._ostrzezenie_faktury:
                ostrzezenia.append(self._ostrzezenie_faktury)
            self._on_zapisano()
            self.destroy()
            if ostrzezenia:
                komunikat_ostrzezenie(
                    master, "Dokument zapisany, ale:\n\n" + "\n\n".join(ostrzezenia)
                )
            else:
                pokaz_toast(master, f"Dokument {wynik['dokument']['numer']} zapisany.")

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_zapisz, False, "Zapisz dokument")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)
