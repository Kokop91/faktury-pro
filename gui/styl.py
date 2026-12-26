# Centralny plik motywu (Faza 16A). Kazda wartosc wizualna uzywana w gui/ ma
# zrodlo TUTAJ - kolory, odstepy, promienie zaokraglen, typografia - zeby
# zmiana wygladu appki nigdy nie wymagala grzebania po wielu plikach widokow.
#
# Kolory sa krotkami (jasny, ciemny) zgodnie z konwencja customtkinter: kazdy
# widget CTk (fg_color/text_color/border_color/hover_color/button_color/...)
# przyjmuje taka krotke i sam wybiera wlasciwy odcien wedlug aktualnego trybu
# wygladu (ctk.set_appearance_mode, patrz gui/nastawienia.py). Dzieki temu
# WSZYSTKIE dotychczasowe widoki dostaly obsluge trybu ciemnego bez zadnych
# zmian w kodzie - odwoluja sie wylacznie do stalych z tego modulu.

import customtkinter as ctk

# Redesign: neutralne, lekko cieple powierzchnie i jeden stonowany akcent.
# Kolor niesie tylko znaczenie (akcja glowna, status), reszta zostaje spokojna.
KOLOR_TLO = ("#F6F6F4", "#161719")
KOLOR_SIDEBAR = ("#EDEDEA", "#1C1D20")
KOLOR_SIDEBAR_TEKST = ("#2A2B2F", "#DCDDE1")
KOLOR_SIDEBAR_HOVER = ("#E2E2DE", "#26272B")
KOLOR_SIDEBAR_AKTYWNY = ("#FFFFFF", "#303238")
KOLOR_AKCENT = ("#2563C9", "#3270D6")
KOLOR_AKCENT_HOVER = ("#1E52A8", "#2A60BC")
# Akcent jako kolor napisu (na ciemnym tle musi byc jasniejszy niz wypelnienie).
KOLOR_LINK = ("#2563C9", "#7FAAF0")
KOLOR_KARTA = ("#FFFFFF", "#202124")
# Powierzchnia o ton glebsza niz karta (ramka w ramce, listy wyboru).
KOLOR_POWIERZCHNIA = ("#F1F1EE", "#292A2E")
KOLOR_POWIERZCHNIA_HOVER = ("#E6E6E2", "#34363B")
KOLOR_OBRAMOWANIE = ("#E2E2DE", "#35373C")
KOLOR_OBRAMOWANIE_POLA = ("#CFCFCA", "#45474E")
KOLOR_TEKST_GLOWNY = ("#1D1E21", "#ECEDEF")
KOLOR_TEKST_DRUGORZEDNY = ("#606369", "#A2A5AD")
KOLOR_TEKST_WYLACZONY = ("#A9ACB3", "#7E8189")
KOLOR_PRZYCISK_WYLACZONY = ("#E2E2DE", "#34363B")
KOLOR_TEKST_PRZYCISK_WYLACZONY = ("#4F5258", "#B4B7BE")
KOLOR_TEKST_NA_AKCENCIE = ("#FFFFFF", "#FFFFFF")
KOLOR_WIERSZ_PARZYSTY = ("#FFFFFF", "#202124")
KOLOR_WIERSZ_NIEPARZYSTY = ("#F7F7F5", "#252629")
KOLOR_WIERSZ_HOVER = ("#EEF2F9", "#2A303B")
KOLOR_WIERSZ_ZAZNACZONY = ("#DFE9FA", "#2B3B58")
KOLOR_NAGLOWEK_TABELI = ("#F1F1EE", "#292A2E")
KOLOR_BLAD = ("#BF342C", "#F58A83")
KOLOR_SUKCES = ("#19703D", "#57C588")
KOLOR_OSTRZEZENIE = ("#9A5908", "#E5AC47")
KOLOR_OSTRZEZENIE_TLO = ("#FBF0D9", "#3B3118")
KOLOR_BLAD_TLO = ("#FBE7E5", "#3D2221")
KOLOR_SUKCES_TLO = ("#E2F3E8", "#173526")
# Wypelnienia przyciskow pod bialy napis (KOLOR_BLAD/OSTRZEZENIE sa w trybie
# ciemnym za jasne - sluza jako kolory tekstu).
KOLOR_BLAD_PRZYCISK = ("#BF342C", "#C0392F")
KOLOR_OSTRZEZENIE_PRZYCISK = ("#9A5908", "#9A5908")

# Ikony (gui/ikony.py) sa rastrowe (PIL), wiec potrzebuja pojedynczego,
# rozwiazanego koloru RGB - nie moga uzyc krotki (jasny, ciemny) jak widgety
# CTk. Te trzy stale sa jedynym miejscem, z ktorego ikony biora kolor, zeby
# zostaly spojne z paleta powyzej.
KOLOR_IKONY_NA_STALE_CIEMNYM = "#FFFFFF"  # przyciski akcentowe - tlo ciemne w obu trybach
KOLOR_IKONY_JASNY_TRYB = "#2A2B2F"  # przyciski drugorzedne (obrys) w trybie jasnym
KOLOR_IKONY_CIEMNY_TRYB = "#DCDDE1"  # przyciski drugorzedne (obrys) w trybie ciemnym

# Kolor tekstu statusu (status_efektywny) w tabelach/szczegolach faktury.
KOLORY_STATUSU: dict[str, tuple[str, str]] = {
    "robocza": KOLOR_TEKST_DRUGORZEDNY,
    "wystawiona": KOLOR_TEKST_GLOWNY,
    "wyslana": KOLOR_TEKST_GLOWNY,
    "oplacona_czesciowo": KOLOR_OSTRZEZENIE,
    "oplacona": KOLOR_SUKCES,
    "po_terminie": KOLOR_BLAD,
    "anulowana": KOLOR_TEKST_DRUGORZEDNY,
}

# Kolor tekstu statusu oferty (Faza 24) - mirror KOLORY_STATUSU. "wygasla" uzywa
# tej samej "pilnosci" co "po_terminie" dla faktur (termin minal, wymaga uwagi).
KOLORY_STATUSU_OFERTY: dict[str, tuple[str, str]] = {
    "robocza": KOLOR_TEKST_DRUGORZEDNY,
    "wyslana": KOLOR_TEKST_GLOWNY,
    "zaakceptowana": KOLOR_SUKCES,
    "odrzucona": KOLOR_BLAD,
    "wygasla": KOLOR_BLAD,
}

# Faza 29 - ZDD (Zamowienie do dostawcy), mirror KOLORY_STATUSU_OFERTY.
KOLORY_STATUSU_ZDD: dict[str, tuple[str, str]] = {
    "robocze": KOLOR_TEKST_DRUGORZEDNY,
    "wyslane": KOLOR_TEKST_GLOWNY,
    "zrealizowane": KOLOR_SUKCES,
    "anulowane": KOLOR_BLAD,
}

SZEROKOSC_SIDEBAR = 220
ODSTEP_MIKRO = 4
ODSTEP_ETYKIETA = 2
ODSTEP_RAMKA_TABELI = 1
ODSTEP_MALY = 8
ODSTEP_SREDNI = 16
ODSTEP_DUZY = 24
PROMIEN_NAROZNIKA = 8
PROMIEN_KARTY = 12
# Wspolny wyglad sekcji (kart) w widokach, szczegolach, formularzach i Ustawieniach.
KARTA = {
    "fg_color": KOLOR_KARTA, "corner_radius": PROMIEN_KARTY,
    "border_width": 1, "border_color": KOLOR_OBRAMOWANIE,
}
WYSOKOSC_NAWIGACJI = 32

# Krotki (nazwa, rozmiar, waga), NIE ctk.CTkFont(...) - CTkFont wymaga juz istniejacego
# roota Tk, a ten modul jest importowany zanim ctk.CTk() powstanie.
NAGLOWEK_1 = ("Segoe UI Semibold", 24, "normal")
NAGLOWEK_2 = ("Segoe UI Semibold", 15, "normal")
NAGLOWEK_KAFELEK = ("Segoe UI Semibold", 26, "normal")
CZCIONKA_ETYKIETA = ("Segoe UI", 13)
CZCIONKA_TRESC = ("Segoe UI", 13)
CZCIONKA_TRESC_POGRUBIONA = ("Segoe UI", 13, "bold")
CZCIONKA_DROBNA = ("Segoe UI", 11)


def zastosuj_motyw() -> None:
    """Przenosi powyzsze tokeny na domyslny motyw customtkinter, wiec kazdy
    widget bez wlasnych kolorow (pola, listy wyboru, przelaczniki, ramki w
    oknach formularzy i szczegolow) wyglada tak samo bez zmian w widokach."""
    akcent = {"fg_color": KOLOR_AKCENT, "hover_color": KOLOR_AKCENT_HOVER}
    motyw = {
        "CTk": {"fg_color": KOLOR_TLO},
        "CTkToplevel": {"fg_color": KOLOR_TLO},
        "CTkFrame": {
            "corner_radius": PROMIEN_KARTY, "fg_color": KOLOR_KARTA,
            "top_fg_color": KOLOR_POWIERZCHNIA, "border_color": KOLOR_OBRAMOWANIE,
        },
        "CTkLabel": {"text_color": KOLOR_TEKST_GLOWNY},
        "CTkButton": {
            **akcent, "corner_radius": PROMIEN_NAROZNIKA,
            "border_color": KOLOR_OBRAMOWANIE_POLA, "text_color": KOLOR_TEKST_NA_AKCENCIE,
            "text_color_disabled": KOLOR_TEKST_WYLACZONY,
        },
        "CTkEntry": {
            "corner_radius": PROMIEN_NAROZNIKA, "border_width": 1, "fg_color": KOLOR_KARTA,
            "border_color": KOLOR_OBRAMOWANIE_POLA, "text_color": KOLOR_TEKST_GLOWNY,
            "placeholder_text_color": KOLOR_TEKST_DRUGORZEDNY,
        },
        "CTkTextbox": {
            "corner_radius": PROMIEN_NAROZNIKA, "border_width": 1, "fg_color": KOLOR_KARTA,
            "border_color": KOLOR_OBRAMOWANIE_POLA, "text_color": KOLOR_TEKST_GLOWNY,
        },
        "CTkOptionMenu": {
            "corner_radius": PROMIEN_NAROZNIKA, "fg_color": KOLOR_POWIERZCHNIA,
            "button_color": KOLOR_POWIERZCHNIA, "button_hover_color": KOLOR_POWIERZCHNIA_HOVER,
            "text_color": KOLOR_TEKST_GLOWNY, "text_color_disabled": KOLOR_TEKST_WYLACZONY,
        },
        "CTkSegmentedButton": {
            "corner_radius": PROMIEN_NAROZNIKA, "fg_color": KOLOR_POWIERZCHNIA_HOVER,
            "selected_color": KOLOR_KARTA, "selected_hover_color": KOLOR_KARTA,
            "unselected_color": KOLOR_POWIERZCHNIA_HOVER,
            "unselected_hover_color": KOLOR_POWIERZCHNIA,
            "text_color": KOLOR_TEKST_GLOWNY, "text_color_disabled": KOLOR_TEKST_WYLACZONY,
        },
        "CTkCheckBox": {
            **akcent, "corner_radius": 5, "border_width": 2,
            "border_color": KOLOR_OBRAMOWANIE_POLA, "text_color": KOLOR_TEKST_GLOWNY,
        },
        "CTkRadioButton": {
            **akcent, "border_color": KOLOR_OBRAMOWANIE_POLA, "text_color": KOLOR_TEKST_GLOWNY,
        },
        "CTkSwitch": {"progress_color": KOLOR_AKCENT, "text_color": KOLOR_TEKST_GLOWNY},
        "CTkProgressBar": {"fg_color": KOLOR_POWIERZCHNIA_HOVER, "progress_color": KOLOR_AKCENT},
        "CTkScrollbar": {
            "button_color": KOLOR_OBRAMOWANIE_POLA, "button_hover_color": KOLOR_TEKST_WYLACZONY,
        },
        "DropdownMenu": {
            "fg_color": KOLOR_KARTA, "hover_color": KOLOR_POWIERZCHNIA,
            "text_color": KOLOR_TEKST_GLOWNY,
        },
        "CTkFont": {"family": "Segoe UI"},
    }
    for nazwa, wartosci in motyw.items():
        ctk.ThemeManager.theme[nazwa].update(wartosci)


def _popraw_nieaktywne_przyciski() -> None:
    """customtkinter zostawia nieaktywnemu przyciskowi kolor akcji, wiec szary
    napis na niebieskim tle jest nieczytelny. Wypelniony przycisk dostaje
    neutralne tlo i ciemny napis - takze przezroczysty (z obrysem), bo jego
    wyszarzony napis na tle karty ma za slaby kontrast."""
    rysuj, opusc = ctk.CTkButton._draw, ctk.CTkButton._on_leave

    def przemaluj(przycisk):
        if przycisk._state != "disabled":
            return
        tlo = przycisk._apply_appearance_mode(KOLOR_PRZYCISK_WYLACZONY)
        napis = przycisk._apply_appearance_mode(KOLOR_TEKST_PRZYCISK_WYLACZONY)
        przycisk._canvas.itemconfig("inner_parts", outline=tlo, fill=tlo)
        if przycisk._text_label is not None:
            przycisk._text_label.configure(bg=tlo, fg=napis)
        if przycisk._image_label is not None:
            przycisk._image_label.configure(bg=tlo)

    def _draw(self, no_color_updates=False):
        rysuj(self, no_color_updates)
        przemaluj(self)

    def _on_leave(self, event=None):
        opusc(self, event)
        przemaluj(self)

    ctk.CTkButton._draw, ctk.CTkButton._on_leave = _draw, _on_leave


# Przy imporcie: kazdy modul budujacy widgety importuje styl wczesniej.
zastosuj_motyw()
_popraw_nieaktywne_przyciski()
