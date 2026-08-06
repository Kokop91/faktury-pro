from typing import Callable

import customtkinter as ctk

from gui import api_client, styl
from gui.watki import uruchom_w_tle
from gui.widgets_pomocnicze import Banner, komunikat_bledu, pokaz_toast, ustaw_tekst_ladowania
from gui.windows.baza_formularza import OknoFormularza


class FormularzWysylkiEmail(OknoFormularza):
    """Maly, wspoldzielony dialog wysylki dokumentu mailem (Faza 31) - mirror
    formularz_platnosci.py. Niezalezny od typu dokumentu: `zadanie_wysylki`
    jest wstrzykiwane przez wywolujacego (mirror Tabela.on_wiersz_kliknij),
    wiec ten sam dialog obsluguje fakture/oferte/dokument magazynowy/ZDD bez
    wiedzy o roznicach miedzy nimi.

    Rozroznia DWA rodzaje niepowodzenia: blad HTTP (np. brak kontrahenta na
    PW/RW/MM) trafia do `blad()` jako `ApiError` i pokazuje modalny komunikat
    (nic nie da sie tu poprawic bez zamkniecia okna); miekkie niepowodzenie
    wysylki SMTP (`powodzenie=False` w odpowiedzi, np. zly adres/brak
    polaczenia z serwerem) zostaje pokazane W BANNERZE, dialog nie zamyka sie
    same, zeby uzytkownik mogl poprawic adres i sprobowac ponownie bez
    otwierania okna od nowa."""

    def __init__(
        self,
        master,
        tytul_dokumentu: str,
        adres_domyslny: str | None,
        zadanie_wysylki: Callable[[str], dict],
    ):
        super().__init__(master)
        self.title("Wyślij mailem")
        self.geometry("420x260")

        self._zadanie_wysylki = zadanie_wysylki

        kontener = ctk.CTkFrame(self, fg_color="transparent")
        kontener.pack(fill="both", expand=True, padx=styl.ODSTEP_DUZY, pady=styl.ODSTEP_DUZY)

        self._banner = Banner(kontener)

        etykieta_dokumentu = ctk.CTkLabel(
            kontener, text=tytul_dokumentu, font=styl.CZCIONKA_TRESC_POGRUBIONA,
            text_color=styl.KOLOR_TEKST_GLOWNY, anchor="w",
        )
        etykieta_dokumentu.pack(fill="x", pady=(0, styl.ODSTEP_SREDNI))
        self._banner.ustaw_geometrie(
            lambda: self._banner.pack(fill="x", pady=(0, styl.ODSTEP_MALY), before=etykieta_dokumentu)
        )

        ctk.CTkLabel(
            kontener, text="Adres e-mail odbiorcy *", font=styl.CZCIONKA_ETYKIETA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY, anchor="w",
        ).pack(fill="x", pady=(0, styl.ODSTEP_ETYKIETA))
        self._pole_adres = ctk.CTkEntry(kontener, font=styl.CZCIONKA_TRESC)
        if adres_domyslny:
            self._pole_adres.insert(0, adres_domyslny)
        self._pole_adres.pack(fill="x", pady=(0, styl.ODSTEP_MALY))

        ctk.CTkLabel(
            kontener,
            text="Dokument zostanie wysłany jako załącznik PDF.",
            font=styl.CZCIONKA_DROBNA,
            text_color=styl.KOLOR_TEKST_DRUGORZEDNY,
            anchor="w",
            wraplength=360,
            justify="left",
        ).pack(fill="x")

        przyciski = ctk.CTkFrame(self, fg_color="transparent")
        przyciski.pack(fill="x", padx=styl.ODSTEP_DUZY, pady=(0, styl.ODSTEP_DUZY))
        ctk.CTkButton(
            przyciski, text="Anuluj", fg_color="transparent", border_width=1,
            border_color=styl.KOLOR_OBRAMOWANIE, text_color=styl.KOLOR_TEKST_GLOWNY,
            hover_color=styl.KOLOR_WIERSZ_NIEPARZYSTY, command=self._zamknij_z_potwierdzeniem,
        ).pack(side="left", expand=True, fill="x", padx=(0, styl.ODSTEP_MALY))
        self._przycisk_wyslij = ctk.CTkButton(
            przyciski, text="Wyślij", fg_color=styl.KOLOR_AKCENT,
            hover_color=styl.KOLOR_AKCENT_HOVER, command=self._wyslij,
        )
        self._przycisk_wyslij.pack(side="left", expand=True, fill="x")
        self.ustaw_akcje_zapisu(self._wyslij, self._przycisk_wyslij)

        self.zapamietaj_stan_poczatkowy()

    def _wyslij(self) -> None:
        adres = self._pole_adres.get().strip()
        if not adres:
            self._banner.pokaz("Podaj adres e-mail odbiorcy.")
            return
        self._banner.ukryj()

        ustaw_tekst_ladowania(self._przycisk_wyslij, True, "Wyślij", "Wysyłanie...")

        def zadanie():
            return self._zadanie_wysylki(adres)

        def sukces(wynik: dict) -> None:
            ustaw_tekst_ladowania(self._przycisk_wyslij, False, "Wyślij")
            if wynik.get("powodzenie"):
                self.destroy()
                pokaz_toast(self.master, wynik.get("komunikat") or "Dokument wysłany mailem.")
            else:
                self._banner.pokaz(wynik.get("komunikat") or "Nie udało się wysłać wiadomości.")

        def blad(e: api_client.ApiError) -> None:
            ustaw_tekst_ladowania(self._przycisk_wyslij, False, "Wyślij")
            komunikat_bledu(self, e.komunikat)

        uruchom_w_tle(self, zadanie, sukces, blad)
