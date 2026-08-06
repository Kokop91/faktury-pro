from typing import Callable

import customtkinter as ctk

from gui import api_client, formatowanie, styl
from gui.watki import uruchom_w_tle
from gui.widgets_pomocnicze import Banner, komunikat_bledu, pokaz_toast, potwierdz, ustaw_tekst_ladowania
from gui.windows.baza_formularza import OknoFormularza

ETYKIETA_AKTYWNA = "Aktywna"
ETYKIETA_ZAKONCZONA = "Zakończona"
_ETYKIETY_WG_STATUSU = {"aktywna": ETYKIETA_AKTYWNA, "zakonczona": ETYKIETA_ZAKONCZONA}
_STATUS_WG_ETYKIETY = {v: k for k, v in _ETYKIETY_WG_STATUSU.items()}


class FormularzBudowy(OknoFormularza):
    """Mala modalna forma (mirror formularz_platnosci.py) - obsluguje zarowno
    szybkie dodanie budowy "w locie" z WyborBudowy (budowa=None, tylko nazwa
    ma sens wypelniac z gory), jak i pelna edycje z SzczegolyBudowy
    (budowa=dict, wszystkie pola wypelnione)."""

    def __init__(
        self,
        master,
        on_zapisano: Callable[[dict], None],
        budowa: dict | None = None,
        nazwa_poczatkowa: str = "",
    ):
        super().__init__(master)
        self.title("Edytuj budowę" if budowa else "Nowa budowa")
        self.geometry("380x480")

        self._budowa = budowa
        self._on_zapisano = on_zapisano

        kontener = ctk.CTkFrame(self, fg_color="transparent")
        kontener.pack(fill="both", expand=True, padx=styl.ODSTEP_DUZY, pady=styl.ODSTEP_DUZY)

        self._banner = Banner(kontener)
        self._banner.ustaw_geometrie(lambda: self._banner.pack(fill="x", pady=(0, styl.ODSTEP_MALY)))

        ctk.CTkLabel(
            kontener, text="Nazwa *", font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        self._pole_nazwa = ctk.CTkEntry(kontener, font=styl.CZCIONKA_TRESC)
        self._pole_nazwa.insert(0, (budowa or {}).get("nazwa", nazwa_poczatkowa))
        self._pole_nazwa.pack(fill="x", pady=(0, styl.ODSTEP_MALY))

        ctk.CTkLabel(
            kontener, text="Adres", font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        self._pole_adres = ctk.CTkEntry(kontener, font=styl.CZCIONKA_TRESC)
        if budowa and budowa.get("adres"):
            self._pole_adres.insert(0, budowa["adres"])
        self._pole_adres.pack(fill="x", pady=(0, styl.ODSTEP_MALY))

        ctk.CTkLabel(
            kontener, text="Data rozpoczęcia (DD.MM.RRRR)", font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        self._pole_data = ctk.CTkEntry(kontener, font=styl.CZCIONKA_TRESC)
        if budowa and budowa.get("data_rozpoczecia"):
            self._pole_data.insert(0, formatowanie.formatuj_date(budowa["data_rozpoczecia"]))
        self._pole_data.pack(fill="x", pady=(0, styl.ODSTEP_MALY))

        ctk.CTkLabel(
            kontener, text="Opis", font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        self._pole_opis = ctk.CTkTextbox(kontener, font=styl.CZCIONKA_TRESC, height=60)
        if budowa and budowa.get("opis"):
            self._pole_opis.insert("1.0", budowa["opis"])
        self._pole_opis.pack(fill="x", pady=(0, styl.ODSTEP_MALY))

        ctk.CTkLabel(
            kontener, text="Status", font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        etykieta_startowa = _ETYKIETY_WG_STATUSU.get(
            (budowa or {}).get("status", "aktywna"), ETYKIETA_AKTYWNA
        )
        self._var_status = ctk.StringVar(value=etykieta_startowa)
        ctk.CTkSegmentedButton(
            kontener,
            values=[ETYKIETA_AKTYWNA, ETYKIETA_ZAKONCZONA],
            variable=self._var_status,
            font=styl.CZCIONKA_TRESC,
            selected_color=styl.KOLOR_AKCENT,
            selected_hover_color=styl.KOLOR_AKCENT_HOVER,
        ).pack(fill="x")

        if budowa is not None:
            self._przycisk_dezaktywuj = ctk.CTkButton(
                kontener,
                text="Dezaktywuj budowę",
                font=styl.CZCIONKA_TRESC,
                fg_color="transparent",
                border_width=1,
                border_color=styl.KOLOR_BLAD,
                text_color=styl.KOLOR_BLAD,
                hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY,
                command=self._dezaktywuj,
            )
            self._przycisk_dezaktywuj.pack(fill="x", pady=(styl.ODSTEP_SREDNI, 0))

        przyciski = ctk.CTkFrame(self, fg_color="transparent")
        przyciski.pack(fill="x", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_DUZY))

        ctk.CTkButton(
            przyciski, text="Anuluj", fg_color="transparent", border_width=1,
            border_color=styl.KOLOR_OBRAMOWANIE, text_color=styl.KOLOR_TEKST_GLOWNY,
            hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY, command=self._zamknij_z_potwierdzeniem,
        ).pack(side="left", expand=True, fill="x", padx=(0, styl.ODSTEP_MALY))
        self._przycisk_zapisz = ctk.CTkButton(
            przyciski, text="Zapisz", fg_color=styl.KOLOR_AKCENT,
            hover_color=styl.KOLOR_AKCENT_HOVER, command=self._zapisz,
        )
        self._przycisk_zapisz.pack(side="left", expand=True, fill="x")
        self.ustaw_akcje_zapisu(self._zapisz, self._przycisk_zapisz)

        self.zapamietaj_stan_poczatkowy()

    def _zebrane_dane(self) -> dict | None:
        nazwa = self._pole_nazwa.get().strip()
        if not nazwa:
            self._banner.pokaz("Nazwa budowy jest wymagana.")
            return None

        dane: dict = {
            "nazwa": nazwa,
            "status": _STATUS_WG_ETYKIETY[self._var_status.get()],
        }
        adres = self._pole_adres.get().strip()
        if adres:
            dane["adres"] = adres
        opis = self._pole_opis.get("1.0", "end-1c").strip()
        if opis:
            dane["opis"] = opis
        tekst_data = self._pole_data.get().strip()
        if tekst_data:
            try:
                dane["data_rozpoczecia"] = formatowanie.parsuj_date_pl(tekst_data).isoformat()
            except ValueError as e:
                self._banner.pokaz(f"Nieprawidłowa data rozpoczęcia: {e}")
                return None

        self._banner.ukryj()
        return dane

    def _zapisz(self) -> None:
        dane = self._zebrane_dane()
        if dane is None:
            return

        ustaw_tekst_ladowania(self._przycisk_zapisz, True, "Zapisz")

        def zadanie():
            if self._budowa is not None:
                return api_client.aktualizuj_budowe(self._budowa["id"], dane)
            return api_client.utworz_budowe(dane)

        def sukces(wynik: dict) -> None:
            self._on_zapisano(wynik)
            self.destroy()
            pokaz_toast(self.master, f"Budowa „{wynik['nazwa']}” zapisana.")

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_zapisz, False, "Zapisz")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)

    def _dezaktywuj(self) -> None:
        if not potwierdz(
            self,
            f"Czy na pewno dezaktywować budowę „{self._budowa['nazwa']}”?\n\n"
            "Powiązane dokumenty pozostaną nietknięte.",
            tytul="Dezaktywuj budowę",
            tekst_tak="Dezaktywuj",
            niebezpieczne=True,
        ):
            return

        ustaw_tekst_ladowania(self._przycisk_dezaktywuj, True, "Dezaktywuj budowę")

        def zadanie():
            api_client.usun_budowe(self._budowa["id"])

        def sukces(_wynik) -> None:
            nazwa = self._budowa["nazwa"]
            self._on_zapisano({**self._budowa, "status": "zakonczona"})
            self.destroy()
            pokaz_toast(self.master, f"Budowa „{nazwa}” dezaktywowana.")

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_dezaktywuj, False, "Dezaktywuj budowę")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)
