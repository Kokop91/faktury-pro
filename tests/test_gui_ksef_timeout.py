"""Przyciski KSeF w GUI: prawdziwe widzety Tk, udawane API, bez sieci i serwera.

Zadania w tle trafiaja do kolejki i sa wykonywane recznie, wiec test decyduje,
co dzieje sie "w trakcie" operacji.
"""

import tkinter as tk
from unittest.mock import MagicMock

import customtkinter as ctk
import pytest
import requests

from gui import api_client, nastawienia
from gui.windows import szczegoly_faktury, widok_faktur


def _faktura(status_ksef, **pola):
    return {"status": "wystawiona", "status_ksef": status_ksef, "ma_upo": False, **pola}


@pytest.mark.parametrize(
    "faktura, wyslij, sprawdz",
    [
        (_faktura("nie_wyslana"), True, False),
        (_faktura("odrzucona"), True, False),
        (_faktura("wysylanie_w_toku"), False, True),
        # czeka w paczce albo serwer jeszcze pracuje
        (_faktura("nie_wyslana", ksef_w_trakcie=True), False, True),
        (_faktura("odrzucona", ksef_w_trakcie=True), False, True),
        (_faktura("przyjeta"), False, True),
        (_faktura("przyjeta", ma_upo=True, ma_xml_ksef=True), False, False),
        (_faktura("przyjeta", ma_upo=True), False, True),
    ],
)
def test_przyciski_ksef(faktura, wyslij, sprawdz):
    assert szczegoly_faktury.akcje_ksef(faktura) == (wyslij, sprawdz)
    assert widok_faktur._faktura_wysylalna_do_ksef(faktura) is wyslij


class Tlo(list):
    def __call__(self, widget, zadanie, sukces, blad, wskaznik=None):
        if wskaznik is not None:
            wskaznik.pokaz_ladowanie()
        self.append((widget, zadanie, sukces, blad))

    def wykonaj(self):
        widget, zadanie, sukces, blad = self.pop(0)
        try:
            wynik = zadanie()
        except api_client.ApiError as e:
            if widget.winfo_exists():
                blad(e)
        else:
            if widget.winfo_exists():
                sukces(wynik)


def _wiersz(faktura_id):
    return _faktura(
        "nie_wyslana", id=faktura_id, numer=f"FV/{faktura_id}", typ_dokumentu="faktura_vat",
        klient_id=1, waluta="PLN", kurs_waluty="1", status_efektywny="wystawiona",
        ksef_w_trakcie=False, numer_ksef=None, przyczyna_korekty=None,
        przyczyna_odrzucenia_ksef=None, ksef_srodowisko=None, data_wystawienia="2026-01-01",
        data_sprzedazy="2026-01-01", termin_platnosci="2026-01-15", wymaga_mpp=False,
        pozycje=[], suma_netto_grosze=100, suma_vat_grosze=23, suma_brutto_grosze=123,
        suma_wplat_grosze=0, kwota_pozostala_grosze=123,
    )


@pytest.fixture(scope="module")
def root():
    try:
        okno = ctk.CTk()
    except tk.TclError as e:
        pytest.skip(f"Brak ekranu dla Tk: {e}")
    # Okno poza ekranem, ale zmapowane: niezmapowane przyciski gubia zdarzenia myszy.
    okno.geometry("1200x700+-3000+-3000")
    okno.update()
    yield okno
    okno.destroy()


@pytest.fixture
def api(monkeypatch):
    """Udawane API: `faktury` to stan "serwera", `wyslane` - zadania wysylki."""
    stan = {"faktury": {i: _wiersz(i) for i in (1, 2)}, "srodowisko": "testowe", "wyslane": []}
    for nazwa in dir(api_client):
        if nazwa.startswith("pobierz_"):
            monkeypatch.setattr(api_client, nazwa, lambda *a, **k: [])
    monkeypatch.setattr(api_client, "pobierz_fakture", lambda i: dict(stan["faktury"][i]))
    monkeypatch.setattr(api_client, "pobierz_faktury", lambda **k: list(stan["faktury"].values()))
    monkeypatch.setattr(api_client, "pobierz_firme", lambda: {})
    monkeypatch.setattr(
        api_client, "pobierz_ustawienia_ksef", lambda: {"srodowisko": stan["srodowisko"]}
    )

    def przekroczony_czas(metoda, url, **kwargs):
        stan["wyslane"].append(url)
        for faktura in stan["faktury"].values():
            faktura["ksef_w_trakcie"] = True
        raise requests.exceptions.ReadTimeout()

    monkeypatch.setattr(api_client.requests, "request", przekroczony_czas)
    monkeypatch.setattr(nastawienia, "wczytaj", lambda *a, **k: None)
    monkeypatch.setattr(nastawienia, "zapisz", lambda *a, **k: None)
    for modul in (szczegoly_faktury, widok_faktur):
        monkeypatch.setattr(modul, "komunikat_bledu", MagicMock())
    return stan


@pytest.fixture
def tlo(monkeypatch):
    kolejka = Tlo()
    for modul in (szczegoly_faktury, widok_faktur):
        monkeypatch.setattr(modul, "uruchom_w_tle", kolejka)
    return kolejka


@pytest.fixture
def widok(root, api, tlo):
    widok = widok_faktur.WidokFaktur(root)
    widok.pack()
    widok.odswiez()
    tlo.wykonaj()
    root.update()
    yield widok
    widok.destroy()


@pytest.fixture
def szczegoly(root, api, tlo):
    szczegoly_faktury.SzczegolyFaktury(root, faktura_id=1, nazwa_klienta="Klient")
    tlo.wykonaj()
    root.update()
    yield
    for okno in _okna(root):
        okno.destroy()


def _okna(root):
    return [w for w in root.winfo_children() if isinstance(w, szczegoly_faktury.SzczegolyFaktury)]


def _widzety(rodzic):
    for dziecko in rodzic.winfo_children():
        yield dziecko
        yield from _widzety(dziecko)


def _przyciski(rodzic, tekst):
    return [
        w for w in _widzety(rodzic) if isinstance(w, ctk.CTkButton) and w.cget("text") == tekst
    ]


def _klik(widzet):
    """Prawdziwe zdarzenie myszy na plotnie widzetu customtkinter."""
    if isinstance(widzet, ctk.CTkButton):  # przycisk reaguje na puszczenie myszy
        widzet._canvas.event_generate("<Enter>")
        widzet._canvas.event_generate("<ButtonRelease-1>")
    else:
        widzet._canvas.event_generate("<Button-1>")


def _checkbox(widok, wiersz):
    (checkbox,) = widok._tabela.grid_slaves(row=wiersz, column=0)
    return checkbox


def _stan(przycisk):
    return str(przycisk.cget("state"))


def test_checkbox_w_trakcie_paczki_nie_odblokowuje_wysylki(root, api, tlo, widok):
    przycisk = widok._przycisk_wyslij_zbiorczo
    _klik(_checkbox(widok, 1))
    assert _stan(przycisk) == "normal"
    _klik(przycisk)

    for _faza in ("odczyt srodowiska", "wysylka"):
        _klik(_checkbox(widok, 2))
        assert _stan(przycisk) == "disabled"
        _klik(_checkbox(widok, 2))
        widok._tabela._checkbox_zaznacz_wszystko.toggle()
        assert _stan(przycisk) == "disabled"
        _klik(przycisk)
        assert len(tlo) == 1
        if _faza == "odczyt srodowiska":
            tlo.wykonaj()
    widok.odswiez()  # odswiezenie listy tez nie zwalnia blokady
    widok._tabela._checkbox_zaznacz_wszystko.toggle()
    assert _stan(przycisk) == "disabled"

    tlo.wykonaj()  # wysylka konczy sie przekroczeniem czasu
    tlo.pop()  # odswiezenie wywolane recznie wyzej
    tlo.wykonaj()  # odswiezenie po timeoutcie

    assert len(api["wyslane"]) == 1
    assert widok._paczka_w_toku is False
    assert _stan(przycisk) == "disabled"  # wszystko jeszcze "w toku" na serwerze
    assert not any(widok._tabela._zaznaczalne_flagi.values())


def test_podwojny_klik_listy_to_jedna_paczka(api, tlo, widok):
    _klik(_checkbox(widok, 1))

    _klik(widok._przycisk_wyslij_zbiorczo)
    _klik(widok._przycisk_wyslij_zbiorczo)

    assert len(tlo) == 1
    tlo.wykonaj()
    tlo.wykonaj()
    assert len(api["wyslane"]) == 1


def test_odswiezenie_nie_zostawia_starych_checkboxow(api, tlo, widok):
    def checkboxy_wierszy():
        return [
            w for w in _widzety(widok._tabela)
            if isinstance(w, ctk.CTkCheckBox)
            and w is not widok._tabela._checkbox_zaznacz_wszystko
        ]

    def odswiez():
        widok.odswiez()
        tlo.wykonaj()

    assert len(checkboxy_wierszy()) == 2
    odswiez()
    assert len(checkboxy_wierszy()) == 2

    del api["faktury"][2]  # krotsza lista
    odswiez()
    assert len(checkboxy_wierszy()) == 1
    assert not widok._tabela.grid_slaves(row=2)

    api["faktury"].clear()  # pusta lista
    odswiez()
    assert checkboxy_wierszy() == []


@pytest.mark.parametrize("akcja", ["sortowanie", "filtrowanie"])
def test_reset_zaznaczenia_zeruje_licznik_i_wylacza_wysylke(api, tlo, widok, akcja):
    _klik(_checkbox(widok, 1))
    assert widok._etykieta_zaznaczonych.cget("text") == "Zaznaczono: 1"
    assert _stan(widok._przycisk_wyslij_zbiorczo) == "normal"

    if akcja == "sortowanie":
        widok._tabela._kliknieto_naglowek("numer")
    else:
        # Wyszukiwarka przebudowuje tabele bez pytania serwera.
        widok._pole_szukaj.insert(0, "FV/1")
        widok._pole_szukaj._entry.focus_force()
        widok.update()
        widok._pole_szukaj._entry.event_generate("<KeyRelease>")
        assert len(widok._tabela._zmienne_zaznaczenia) == 1
        assert not tlo

    assert widok._tabela.pobierz_zaznaczone_id() == []
    assert widok._etykieta_zaznaczonych.cget("text") == "Zaznaczono: 0"
    assert _stan(widok._przycisk_wyslij_zbiorczo) == "disabled"


@pytest.mark.parametrize("powod", ["rezygnacja", "blad"])
def test_lista_po_niewyslaniu_znow_pozwala_wyslac(monkeypatch, api, tlo, widok, powod):
    api["srodowisko"] = "produkcyjne"
    monkeypatch.setattr(widok_faktur, "potwierdz", lambda *a, **k: False)
    _klik(_checkbox(widok, 1))
    _klik(widok._przycisk_wyslij_zbiorczo)

    if powod == "blad":
        tlo.pop(0)[3](api_client.ApiError("Brak polaczenia"))
    else:
        tlo.wykonaj()

    assert _stan(widok._przycisk_wyslij_zbiorczo) == "normal"
    assert not tlo and not api["wyslane"]


def test_podwojny_klik_i_timeout_zostawiaja_jedno_okno(root, api, tlo, szczegoly):
    (przycisk,) = _przyciski(_okna(root)[0], "Wyślij do KSeF")

    _klik(przycisk)
    _klik(przycisk)

    assert len(tlo) == 1
    tlo.wykonaj()  # srodowisko
    _klik(przycisk)
    assert len(tlo) == 1
    tlo.wykonaj()  # wysylka: przekroczony czas
    tlo.wykonaj()  # zaladowanie nowego okna
    root.update()

    assert len(api["wyslane"]) == 1
    (okno,) = _okna(root)
    assert not _przyciski(okno, "Wyślij do KSeF")
    assert len(_przyciski(okno, "Sprawdź status KSeF")) == 1
    szczegoly_faktury.komunikat_bledu.assert_called_once()


def test_rezygnacja_z_produkcji_odblokowuje_przycisk(monkeypatch, root, api, tlo, szczegoly):
    api["srodowisko"] = "produkcyjne"
    monkeypatch.setattr(szczegoly_faktury, "potwierdz", lambda *a, **k: False)
    (przycisk,) = _przyciski(_okna(root)[0], "Wyślij do KSeF")
    _klik(przycisk)

    tlo.wykonaj()

    assert _stan(przycisk) == "normal"
    assert przycisk.cget("text") == "Wyślij do KSeF"
    assert not tlo and not api["wyslane"]
