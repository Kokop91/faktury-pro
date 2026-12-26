"""Okna na ekranie 1920x1080 ze skala Windows 150% oraz drobne poprawki 1.3.2.

Prawdziwe widzety Tk i prawdziwe API na bazie testowej (TestClient) - bez
serwera, sieci i integracji. Udawany obszar roboczy lezy poza ekranem.
"""

import tkinter as tk
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock

import customtkinter as ctk
import pytest

from app.services import inwentaryzacja_service, magazyn_service
from app.services.pdf import _jinja_env
from app.schemas.inwentaryzacja import InwentaryzacjaCreate
from app.schemas.magazyn import DokumentMagazynowyCreate, PozycjaDokumentuMagazynowegoCreate
from app.schemas.szablon_cykliczny import PozycjaSzablonuCyklicznegoCreate, SzablonCyklicznyCreate
from app.models.dokument_kosztowy import DokumentKosztowy
from app.models.enums import StatusFaktury, TypDokumentuMagazynowego
from app.services import faktury as faktury_service
from app.services import faktury_cykliczne
from gui import api_client, formatowanie, geometria, ikony, nastawienia
from tests import factories

SKALA = 1.5
# 1920x1080 minus pasek zadan (72 px przy 150%).
OBSZAR = (-4000, -4000, 1920, 1008)


@pytest.mark.parametrize("rozmiar", [(820, 780), (940, 780), (1150, 720), (560, 640), (420, 660)])
def test_okno_miesci_sie_w_obszarze_roboczym(rozmiar):
    szer, wys, x, y = geometria.dopasuj_geometrie(*rozmiar, (0, 0, 1920, 1008), SKALA)
    assert 0 <= x and x + (szer + geometria.MARGINES_RAMKI_X) * SKALA <= 1920
    assert 0 <= y and y + (wys + geometria.MARGINES_RAMKI_Y) * SKALA <= 1008


def test_male_okno_nie_rosnie_i_jest_wysrodkowane():
    assert geometria.dopasuj_geometrie(380, 260, (0, 0, 1920, 1040), 1.0) == (380, 260, 762, 370)


def test_zapamietana_pozycja_spoza_ekranu_wraca_na_ekran():
    szer, wys, x, y = geometria.dopasuj_geometrie(
        1150, 720, (0, 0, 1920, 1008), SKALA, (1500, -40)
    )
    assert x + szer * SKALA <= 1920 and y == 0


def test_data_ze_strefa_jest_pokazana_lokalnie():
    utc = datetime(2026, 7, 1, 12, 30, tzinfo=timezone.utc)
    oczekiwane = utc.astimezone().strftime("%d.%m.%Y %H:%M")
    assert formatowanie.formatuj_data_czas(utc.isoformat()) == oczekiwane
    assert formatowanie.formatuj_data_czas("2026-07-01T12:30:00") == "01.07.2026 12:30"


@pytest.mark.parametrize(
    "ilosc, tekst",
    [("3.000", "3"), ("2.500", "2,5"), ("0.125", "0,125"), ("100.000", "100"), ("-2.000", "-2")],
)
def test_ilosc_na_wydruku(ilosc, tekst):
    assert _jinja_env.filters["ilosc"](Decimal(ilosc)) == tekst


@pytest.mark.parametrize(
    "szablon",
    ["bazowy.html", "oferta.html", "dokument_magazynowy.html", "zamowienie_do_dostawcy.html"],
)
def test_szablony_pdf_formatuja_ilosc(szablon):
    zrodlo = _jinja_env.loader.get_source(_jinja_env, szablon)[0]
    assert "{{ pozycja.ilosc | ilosc }}" in zrodlo


# --- Widzety ---------------------------------------------------------------


@pytest.fixture(scope="module")
def root():
    try:
        okno = ctk.CTk()
    except tk.TclError as e:
        pytest.skip(f"Brak ekranu dla Tk: {e}")
    okno.geometry("300x200+-3000+-3000")
    okno.update()
    yield okno
    okno.destroy()


@pytest.fixture
def ekran150(root, monkeypatch):
    """Laczna skala 150% niezaleznie od DPI maszyny z testami."""
    dpi = ctk.ScalingTracker.get_window_dpi_scaling(root)
    ctk.set_window_scaling(SKALA / dpi)
    ctk.set_widget_scaling(SKALA / dpi)
    monkeypatch.setattr(geometria, "obszar_roboczy", lambda *a, **k: OBSZAR)
    # Maksymalizacja uzylaby prawdziwego monitora (test_gui_ekran_startowy.py) -
    # tu sprawdzamy rozmiar okna po przywroceniu.
    from gui.windows import glowne_okno

    for modul in (geometria, glowne_okno):
        monkeypatch.setattr(modul, "zmaksymalizuj", lambda okno: None)
    monkeypatch.setattr(nastawienia, "wczytaj", lambda *a, **k: None)
    monkeypatch.setattr(nastawienia, "zapisz", lambda *a, **k: None)
    # Obrazki ikon naleza do roota testu - nie moga przejsc do kolejnych modulow.
    monkeypatch.setattr(ikony, "_cache", {})
    yield
    for okno in root.winfo_children():
        if isinstance(okno, ctk.CTkToplevel):
            okno.destroy()
    ctk.set_window_scaling(1.0)
    ctk.set_widget_scaling(1.0)


@pytest.fixture
def api(monkeypatch, client, seed_firma):
    """api_client gada z TestClient, a zadania w tle czekaja w kolejce."""
    monkeypatch.setattr(
        api_client.requests,
        "request",
        lambda metoda, url, timeout=None, **k: client.request(
            metoda, url.removeprefix(api_client.BASE_URL), **k
        ),
    )
    kolejka = []

    def w_tle(widget, zadanie, sukces, blad, wskaznik=None):
        kolejka.append((zadanie, sukces, blad))

    def dokoncz():
        while kolejka:
            zadanie, sukces, blad = kolejka.pop(0)
            try:
                wynik = zadanie()
            except api_client.ApiError as e:
                blad(e)
            else:
                sukces(wynik)

    def otworz(modul, klasa, *args, **kwargs):
        monkeypatch.setattr(modul, "uruchom_w_tle", w_tle)
        blad_okna = MagicMock()
        monkeypatch.setattr(modul, "komunikat_bledu", blad_okna, raising=False)
        okno = getattr(modul, klasa)(*args, **kwargs)
        dokoncz()
        assert not blad_okna.called, blad_okna.call_args
        _ulozyc(okno)
        return okno

    otworz.dokoncz = dokoncz
    return otworz


def _ulozyc(okno):
    # Kilka obiegow petli: <Configure> -> zawijanie paska -> ponowny uklad.
    for _ in range(4):
        okno.after(60)
        okno.update()


def _widzety(rodzic):
    for dziecko in rodzic.winfo_children():
        yield dziecko
        yield from _widzety(dziecko)


def _przycisk(okno, tekst):
    przyciski = [w for w in _widzety(okno) if isinstance(w, ctk.CTkButton)]
    pasujace = [w for w in przyciski if w.cget("text") == tekst]
    assert len(pasujace) == 1, (tekst, [w.cget("text") for w in przyciski])
    return pasujace[0]


def _assert_widoczny(okno, widzet):
    """Caly widzet lezy w oknie i nie jest przyciety przez zadnego rodzica."""
    assert widzet.winfo_ismapped(), widzet
    lewo, gora = widzet.winfo_rootx(), widzet.winfo_rooty()
    prawo, dol = lewo + widzet.winfo_width(), gora + widzet.winfo_height()
    assert widzet.winfo_height() >= widzet.winfo_reqheight() - 1, "zgnieciony"
    rodzic = widzet.master
    while rodzic is not None:
        assert rodzic.winfo_rootx() <= lewo + 1 and prawo <= rodzic.winfo_rootx() + rodzic.winfo_width() + 1
        assert rodzic.winfo_rooty() <= gora + 1 and dol <= rodzic.winfo_rooty() + rodzic.winfo_height() + 1
        if rodzic is okno:
            return
        rodzic = rodzic.master


def _assert_na_ekranie(okno):
    assert okno.winfo_width() <= OBSZAR[2]
    assert okno.winfo_height() + geometria.MARGINES_RAMKI_Y * SKALA <= OBSZAR[3]


def _assert_tabele_maja_wysokosc(okno):
    from gui.windows.tabela import Tabela

    tabele = [w for w in _widzety(okno) if isinstance(w, Tabela)]
    for tabela in tabele:
        assert tabela._parent_canvas.winfo_height() >= 80, "tabela zgnieciona"
    return tabele


def test_szczegoly_faktury(root, ekran150, api, db_session):
    from gui.windows import szczegoly_faktury

    faktura = factories.build_faktura(db_session)
    # Wystawiona pokazuje wszystkie akcje, takze KSeF i platnosc.
    faktury_service.zmien_status_faktury(db_session, faktura.id, StatusFaktury.WYSTAWIONA)
    okno = api(szczegoly_faktury, "SzczegolyFaktury", root, faktura_id=faktura.id)

    _assert_na_ekranie(okno)
    assert len(_assert_tabele_maja_wysokosc(okno)) >= 3
    for tekst in ("Pobierz PDF", "Drukuj", "Wyślij mailem", "Wyślij do KSeF", "Dodaj płatność"):
        _assert_widoczny(okno, _przycisk(okno, tekst))


def test_szczegoly_oferty_i_zamowienia(root, ekran150, api, db_session):
    from gui.windows import szczegoly_oferty, szczegoly_zamowienia_do_dostawcy

    oferta = factories.build_oferta(db_session)
    okno = api(szczegoly_oferty, "SzczegolyOferty", root, oferta_id=oferta.id)
    _assert_na_ekranie(okno)
    _assert_tabele_maja_wysokosc(okno)
    for tekst in ("Pobierz PDF", "Drukuj", "Wyślij mailem"):
        _assert_widoczny(okno, _przycisk(okno, tekst))
    okno.destroy()

    zamowienie = factories.build_zamowienie_do_dostawcy(db_session)
    okno = api(
        szczegoly_zamowienia_do_dostawcy, "SzczegolyZamowieniaDoDostawcy", root,
        zamowienie_id=zamowienie.id,
    )
    _assert_na_ekranie(okno)
    _assert_tabele_maja_wysokosc(okno)
    for tekst in ("Pobierz PDF", "Drukuj", "Wyślij mailem"):
        _assert_widoczny(okno, _przycisk(okno, tekst))


def test_pozostale_okna_szczegolow(root, ekran150, api, db_session):
    from gui.windows import (
        szczegoly_budowy,
        szczegoly_inwentaryzacji,
        szczegoly_produktu,
        szczegoly_szablonu_cyklicznego,
    )

    budowa = factories.build_budowa(db_session)
    produkt = factories.build_produkt(db_session)
    usluga = factories.build_produkt(db_session, jest_magazynowy=False)
    magazyn = factories.build_magazyn(db_session)
    klient = factories.build_klient(db_session)
    szablon = faktury_cykliczne.utworz_szablon(
        db_session,
        SzablonCyklicznyCreate(
            klient_id=klient.id,
            czestotliwosc="miesieczna",
            dzien_generowania=1,
            data_poczatku=date.today(),
            pozycje=[
                PozycjaSzablonuCyklicznegoCreate(
                    nazwa="Abonament", ilosc=Decimal("1"), jednostka_miary="szt",
                    cena_netto_grosze=100, stawka_vat="23",
                )
            ],
        ),
    )
    inwentaryzacja = inwentaryzacja_service.otworz_inwentaryzacje(
        db_session, InwentaryzacjaCreate(magazyn_id=magazyn.id)
    )

    for modul, klasa, argumenty in (
        (szczegoly_budowy, "SzczegolyBudowy", {"budowa_id": budowa.id}),
        (szczegoly_produktu, "SzczegolyProduktu", {"produkt_id": produkt.id}),
        (szczegoly_produktu, "SzczegolyProduktu", {"produkt_id": usluga.id}),
        (szczegoly_szablonu_cyklicznego, "SzczegolySzablonuCyklicznego", {"szablon_id": szablon.id}),
        (szczegoly_inwentaryzacji, "SzczegolyInwentaryzacji", {"inwentaryzacja_id": inwentaryzacja.id}),
    ):
        okno = api(modul, klasa, root, **argumenty)
        _assert_na_ekranie(okno)
        _assert_tabele_maja_wysokosc(okno)
        if modul is szczegoly_inwentaryzacji:
            _assert_widoczny(okno, _przycisk(okno, "Zapisz postęp"))
        if modul is szczegoly_budowy:  # przebudowa okna w miejscu
            okno._po_edycji({})
            api.dokoncz()
            _ulozyc(okno)
            _assert_tabele_maja_wysokosc(okno)
        okno.destroy()


def test_szczegoly_dokumentow(root, ekran150, api, db_session, seed_firma):
    from gui.windows import szczegoly_dokumentu_kosztowego, szczegoly_dokumentu_magazynowego

    wydanie, _ = magazyn_service.utworz_dokument_magazynowy(
        db_session,
        DokumentMagazynowyCreate(
            typ=TypDokumentuMagazynowego.PZ,
            data_dokumentu=date.today(),
            magazyn_docelowy_id=factories.build_magazyn(db_session).id,
            pozycje=[
                PozycjaDokumentuMagazynowegoCreate(
                    produkt_id=factories.build_produkt(db_session).id, ilosc=Decimal("3")
                )
            ],
        ),
    )
    koszt = DokumentKosztowy(
        firma_id=seed_firma.id,
        numer_faktury="FK/1",
        numer_ksef="5252399825-20260101-000000000000-00",
        data_wystawienia=date.today(),
        data_trwalego_zapisu=datetime.now(timezone.utc),
        waluta="PLN",
        netto_grosze=100,
        brutto_grosze=123,
        vat_grosze_pln=23,
        xml_oryginalny="<x/>",
    )
    db_session.add(koszt)
    db_session.commit()

    for modul, klasa, dokument_id in (
        (szczegoly_dokumentu_magazynowego, "SzczegolyDokumentuMagazynowego", wydanie.id),
        (szczegoly_dokumentu_kosztowego, "SzczegolyDokumentuKosztowego", koszt.id),
    ):
        okno = api(modul, klasa, root, dokument_id=dokument_id)
        _assert_na_ekranie(okno)
        _assert_tabele_maja_wysokosc(okno)
        okno.destroy()


def test_nowa_faktura_i_nowy_klient(root, ekran150, api):
    from gui.windows import formularz_faktury, formularz_klienta

    okno = api(formularz_faktury, "FormularzFaktury", root, on_zapisano=lambda: None)
    _assert_na_ekranie(okno)
    wystaw = [
        w for w in _widzety(okno)
        if isinstance(w, ctk.CTkButton) and w.cget("text").startswith("Wystaw")
    ]
    assert wystaw
    for przycisk in wystaw:
        _assert_widoczny(okno, przycisk)
    okno.destroy()

    okno = api(formularz_klienta, "FormularzKlienta", root, on_zapisano=lambda: None)
    _assert_na_ekranie(okno)
    _assert_widoczny(okno, _przycisk(okno, "Zapisz"))
    _assert_widoczny(okno, _przycisk(okno, "Anuluj"))


def test_kreator_pokazuje_dalej(root, ekran150, monkeypatch):
    monkeypatch.setattr(tk, "_default_root", None)
    from gui.windows.kreator_pierwszego_uruchomienia import _Kreator

    okno = _Kreator(firma_istnieje=False, haslo_ustawione=False)
    try:
        _ulozyc(okno)
        _assert_na_ekranie(okno)
        _assert_widoczny(okno, okno._przycisk_dalej)
    finally:
        okno.destroy()


def test_glowne_okno(ekran150, monkeypatch):
    from gui.windows import glowne_okno

    monkeypatch.setattr(tk, "_default_root", None)
    for nazwa in ("uruchom_w_tle",):
        monkeypatch.setattr(glowne_okno, nazwa, lambda *a, **k: None)
    monkeypatch.setattr(glowne_okno.GlowneOkno, "_pokaz_widok", lambda self, klucz, **k: None)
    # Zapamietane z wiekszego ekranu.
    monkeypatch.setattr(nastawienia, "wczytaj", lambda *a, **k: "2400x1300+100+100")
    okno = glowne_okno.GlowneOkno()
    try:
        _ulozyc(okno)
        _assert_na_ekranie(okno)
        _assert_widoczny(okno, okno._pasek_boczny._przyciski["ustawienia"])
    finally:
        okno.destroy()


def test_kafelek_dashboardu_lamie_dlugi_napis(root, ekran150):
    from gui.windows.widok_dashboard import _Kafelek

    ramka = ctk.CTkToplevel(root)
    ramka.geometry("170x200+-3000+-3000")
    kafelek = _Kafelek(ramka, "Przychód w tym miesiącu", "Brak danych", "kosztów w tym miesiącu",
                       None, lambda: None)
    kafelek.pack(fill="x")
    _ulozyc(ramka)

    for etykieta in kafelek._etykiety:
        assert etykieta.winfo_reqwidth() <= kafelek.winfo_width(), etykieta.cget("text")


def _kolko(widzet, delta):
    widzet.event_generate("<MouseWheel>", delta=delta)
    widzet.update()


def _pozycja(**pola):
    pozycja = dict(
        nazwa="Montaż", ilosc="3.000", jednostka_miary="szt", cena_netto_grosze=100,
        stawka_vat="23", wartosc_netto_grosze=300, wartosc_vat_grosze=69,
        wartosc_brutto_grosze=369,
    )
    return {**pozycja, **pola}


def _tabela_pozycji(okno):
    from gui.windows.tabela import Tabela

    return next(w for w in _widzety(okno) if isinstance(w, Tabela))


@pytest.mark.parametrize("liczba_pozycji", [1, 60])
def test_kolko_nad_pozycjami_przewija_tresc(root, ekran150, api, db_session, liczba_pozycji):
    from gui.windows import szczegoly_faktury

    faktura = factories.build_faktura(db_session)
    okno = api(szczegoly_faktury, "SzczegolyFaktury", root, faktura_id=faktura.id)
    tabela = _tabela_pozycji(okno)
    tabela.ustaw_dane([_pozycja() for _ in range(liczba_pozycji)])
    _ulozyc(okno)
    tresc = next(w for w in _widzety(okno) if isinstance(w, geometria.PrzewijanaTresc))
    tresc_canvas, tabela_canvas = tresc._parent_canvas, tabela._parent_canvas
    komorka = tabela.winfo_children()[-1]._label

    for cel in (komorka, tabela_canvas, tabela._scrollbar._canvas):
        for delta, koniec in ((-120, 1.0), (120, 0.0)):
            tresc_canvas.yview_moveto(0.5 if delta < 0 else 1.0)
            tabela_canvas.yview_moveto(koniec)  # tabela nie ma dokad przewijac
            okno.update()
            przed = tresc_canvas.yview()
            _kolko(cel, delta)
            assert tresc_canvas.yview() != przed, (cel, delta)

    if liczba_pozycji > 1:  # dopoki tabela ma co przewijac, tresc stoi
        tresc_canvas.yview_moveto(0.0)
        tabela_canvas.yview_moveto(0.0)
        okno.update()
        przed = tresc_canvas.yview()
        _kolko(komorka, -120)
        assert tresc_canvas.yview() == przed
        assert tabela_canvas.yview()[0] > 0.0


def _teksty(tabela):
    return [w.cget("text") for w in tabela.winfo_children() if isinstance(w, ctk.CTkLabel)]


def test_szczegoly_pokazuja_ilosc_bez_zbednych_zer(root, ekran150, api, db_session):
    from gui.windows import szczegoly_faktury, szczegoly_oferty, szczegoly_zamowienia_do_dostawcy

    for modul, klasa, argument, dokument in (
        (szczegoly_faktury, "SzczegolyFaktury", "faktura_id", factories.build_faktura(db_session)),
        (szczegoly_oferty, "SzczegolyOferty", "oferta_id", factories.build_oferta(db_session)),
        (
            szczegoly_zamowienia_do_dostawcy, "SzczegolyZamowieniaDoDostawcy", "zamowienie_id",
            factories.build_zamowienie_do_dostawcy(db_session),
        ),
    ):
        okno = api(modul, klasa, root, **{argument: dokument.id})
        teksty = _teksty(_tabela_pozycji(okno))
        assert "1" in teksty and "1.000" not in teksty, (klasa, teksty)
        okno.destroy()


def test_dlugie_kwoty_w_pozycjach_nie_sa_przycinane(root, ekran150, api, db_session):
    from gui.windows import szczegoly_faktury

    faktura = factories.build_faktura(db_session)
    okno = api(szczegoly_faktury, "SzczegolyFaktury", root, faktura_id=faktura.id)
    tabela = _tabela_pozycji(okno)
    kwoty = ("cena_netto_grosze", "wartosc_netto_grosze", "wartosc_vat_grosze", "wartosc_brutto_grosze")
    tabela.ustaw_dane(
        [_pozycja()],
        formatery={k: lambda _p: formatowanie.formatuj_kwote(98765432100) for k in kwoty},
    )
    _ulozyc(okno)
    for etykieta in tabela.winfo_children():
        if isinstance(etykieta, ctk.CTkLabel):
            assert etykieta._label.winfo_reqwidth() <= etykieta.winfo_width(), etykieta.cget("text")


@pytest.mark.parametrize("szerokosc", [170, 220, 400])
def test_kafelek_nie_lamie_liczby(root, ekran150, szerokosc):
    from tkinter.font import Font

    from gui.windows.widok_dashboard import _Kafelek

    ramka = ctk.CTkToplevel(root)
    ramka.geometry(f"{szerokosc}x200+-3000+-3000")
    kafelek = _Kafelek(ramka, "Należności", "380 448,64 PLN", None, None, lambda: None)
    kafelek.pack(fill="x")
    _ulozyc(ramka)

    etykieta = kafelek._etykiety[1]
    rodzina, rozmiar, grubosc = etykieta.cget("font")
    szerokosc_liczby = Font(ramka, family=rodzina, size=-rozmiar, weight=grubosc).measure("380 448,64")
    assert szerokosc_liczby <= etykieta.cget("wraplength")
    if szerokosc == 400:
        assert rozmiar == 26


@pytest.mark.parametrize("kwota", [98765432100, 113998821367, 99999999999999])
def test_skrajne_kwoty_i_dluga_nazwa_w_pozycjach(root, ekran150, api, db_session, kwota):
    from gui.windows import szczegoly_faktury, szczegoly_oferty, szczegoly_zamowienia_do_dostawcy

    nazwa = "Bardzo długa nazwa towaru z pełnym opisem parametrów technicznych " * 3
    kwoty = ("cena_netto_grosze", "wartosc_netto_grosze", "wartosc_vat_grosze", "wartosc_brutto_grosze")
    for modul, klasa, argument, dokument in (
        (szczegoly_faktury, "SzczegolyFaktury", "faktura_id", factories.build_faktura(db_session)),
        (szczegoly_oferty, "SzczegolyOferty", "oferta_id", factories.build_oferta(db_session)),
        (
            szczegoly_zamowienia_do_dostawcy, "SzczegolyZamowieniaDoDostawcy", "zamowienie_id",
            factories.build_zamowienie_do_dostawcy(db_session),
        ),
    ):
        okno = api(modul, klasa, root, **{argument: dokument.id})
        tabela = _tabela_pozycji(okno)
        tabela.ustaw_dane(
            [_pozycja(nazwa=nazwa)],
            formatery={k: lambda _p: formatowanie.formatuj_kwote(kwota) for k in kwoty},
        )
        _ulozyc(okno)
        komorki = [w for w in tabela.winfo_children() if isinstance(w, ctk.CTkLabel)]
        for etykieta in komorki:
            assert etykieta._label.winfo_reqwidth() <= etykieta.winfo_width(), (klasa, etykieta.cget("text"))
            assert etykieta.winfo_rootx() + etykieta.winfo_width() <= (
                tabela._parent_canvas.winfo_rootx() + tabela._parent_canvas.winfo_width()
            ), (klasa, etykieta.cget("text"))
        teksty = _teksty(tabela)
        assert any(t.startswith("Bardzo") and t.endswith("…") for t in teksty), teksty
        skrocona = next(w for w in komorki if getattr(w, "pelny_tekst", None))
        skrocona._label.event_generate("<Enter>")
        assert skrocona.dymek.winfo_children()[0].cget("text").split() == nazwa.split()
        skrocona._label.event_generate("<Leave>")
        assert skrocona.dymek is None
        rozmiary = {w.cget("font")[1] for w in komorki}
        print(klasa, kwota, "czcionka", rozmiary, "PLN pod kwota:", any("\n" in t for t in teksty))
        liczba = formatowanie.formatuj_kwote(kwota).removesuffix(" PLN")
        assert sum(t.split("\n")[0].removesuffix(" PLN") == liczba for t in teksty) == 4, teksty
        okno.destroy()


@pytest.mark.parametrize("delta", [-120, 120])
def test_kolko_na_ramce_i_pasku_przewija_tabele_jak_nad_komorka(root, ekran150, api, db_session, delta):
    from gui.windows import szczegoly_faktury

    faktura = factories.build_faktura(db_session)
    okno = api(szczegoly_faktury, "SzczegolyFaktury", root, faktura_id=faktura.id)
    tabela = _tabela_pozycji(okno)
    tabela.ustaw_dane([_pozycja() for _ in range(30)])
    _ulozyc(okno)
    canvas = tabela._parent_canvas
    kroki = {}
    for nazwa, cel in (
        ("komorka", tabela.winfo_children()[-1]._label),
        ("ramka", tabela._parent_frame._canvas),
        ("pasek", tabela._scrollbar._canvas),
    ):
        canvas.yview_moveto(0.4)
        okno.update()
        przed = canvas.canvasy(0)
        _kolko(cel, delta)
        kroki[nazwa] = canvas.canvasy(0) - przed
    assert kroki["komorka"] != 0
    assert kroki["ramka"] == kroki["pasek"] == kroki["komorka"], kroki


@pytest.mark.parametrize("szerokosc", [130, 150, 170, 190, 220, 260])
def test_kafelek_miliardowa_kwota_w_jednym_wierszu(root, ekran150, szerokosc):
    from tkinter.font import Font

    from gui.windows.widok_dashboard import _Kafelek

    ramka = ctk.CTkToplevel(root)
    ramka.geometry(f"{szerokosc}x200+-3000+-3000")
    kafelek = _Kafelek(ramka, "Należności", "1 139 988 213,67 PLN", None, None, lambda: None)
    kafelek.pack(fill="x")
    _ulozyc(ramka)

    napis = kafelek._etykiety[1]._label
    szerokosc_liczby = Font(ramka, font=napis.cget("font")).measure("1 139 988 213,67")
    assert szerokosc_liczby <= int(str(napis.cget("wraplength")))


def test_kafelek_nie_lamie_liczby_przy_zmianie_rozmiaru_i_maksymalizacji(root, ekran150):
    """Ten sam kafelek przez wszystkie szerokosci, w gore (maksymalizacja)
    i z powrotem. Gdzie Tk zlamie napis, sprawdza element canvas - uklada
    tekst tak samo jak etykieta. Czcionka musi byc napisem z etykiety:
    Font(font=...) przelicza piksele na punkty i zawyza szerokosc."""
    from gui.windows.widok_dashboard import _Kafelek

    liczba = "1 140 083 531,24"
    ramka = ctk.CTkToplevel(root)
    ramka.geometry("180x200+-3000+-3000")
    kafelek = _Kafelek(ramka, "Należności", f"{liczba} PLN", None, None, lambda: None)
    kafelek.pack(fill="x")
    _ulozyc(ramka)
    plotno = tk.Canvas(ramka)
    napis = kafelek._etykiety[1]._label

    zlamane = []
    for szerokosc in [*range(180, 421), 1504, 1920, 1504, *range(420, 179, -7)]:
        ramka.geometry(f"{szerokosc}x200+-3000+-3000")
        for _ in range(3):
            ramka.update()
        czcionka = str(napis.cget("font"))
        element = plotno.create_text(
            0, 0, anchor="nw", text=f"{liczba} PLN", font=czcionka,
            width=int(str(napis.cget("wraplength"))),
        )
        wiersz = int(ramka.tk.call("font", "metrics", czcionka, "-linespace"))
        _, gora, _, dol = plotno.bbox(element)
        if dol - gora > 1.5 * wiersz:
            poczatek_drugiego = plotno.index(element, f"@0,{int(1.5 * wiersz)}")
            if poczatek_drugiego < len(liczba):
                zlamane.append(szerokosc)
        plotno.delete(element)

    assert not zlamane


def test_formularze_pokazuja_ilosc_bez_zbednych_zer(root, ekran150):
    from gui.windows.wiersz_pozycji import WierszPozycji

    wiersz = WierszPozycji(root, lambda _w: None, lambda: None)
    for surowa, oczekiwana in (("3.000", "3"), ("2.500", "2,5"), ("100.000", "100")):
        wiersz.wczytaj_dane(_pozycja(ilosc=surowa))
        assert wiersz.pole_ilosc.get() == oczekiwana
        assert Decimal(wiersz.pobierz_dane()["ilosc"]) == Decimal(surowa)
    wiersz.destroy()


@pytest.mark.parametrize("nazwa", ["formularz_wz_z_faktury", "formularz_pz_z_zamowienia"])
def test_wz_pz_wypelniaja_ilosc_sformatowana(nazwa):
    import importlib
    import inspect

    zrodlo = inspect.getsource(importlib.import_module(f"gui.windows.{nazwa}"))
    assert 'ilosc_poczatkowa=formatowanie.formatuj_ilosc(pozycja["ilosc"])' in zrodlo


def test_nieaktywny_przycisk_ma_czytelny_napis(root):
    from gui import styl

    def jasnosc(kolor):
        kanaly = [w / 65535 for w in root.winfo_rgb(kolor)]
        r, g, b = [k / 12.92 if k <= 0.04045 else ((k + 0.055) / 1.055) ** 2.4 for k in kanaly]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    przycisk = ctk.CTkButton(root, text="Wyślij zaznaczone do KSeF", state="disabled")

    def sprawdz():
        napis = przycisk._text_label
        jasny, ciemny = sorted((jasnosc(napis.cget("fg")), jasnosc(napis.cget("bg"))), reverse=True)
        assert (jasny + 0.05) / (ciemny + 0.05) >= 4.5

    sprawdz()
    przycisk._on_leave()  # zjechanie myszą nie przywraca koloru akcji
    sprawdz()
    przycisk.configure(state="normal")
    assert przycisk._text_label.cget("bg") == przycisk._apply_appearance_mode(styl.KOLOR_AKCENT)
    przycisk.destroy()


def test_naglowek_listy_zawija_sie_w_waskim_oknie(root):
    okno = ctk.CTkToplevel(root)
    pasek = ctk.CTkFrame(okno)
    pasek.pack(fill="x")
    pasek.grid_columnconfigure(0, weight=1)
    widgety = [ctk.CTkLabel(pasek, text="Zamówienia do dostawców")]
    widgety += [ctk.CTkButton(pasek, text=f"Akcja {n}", width=200) for n in range(3)]
    for kolumna, widget in enumerate(widgety):
        widget.grid(row=0, column=kolumna)
    geometria.zawijaj_naglowek(pasek)

    okno.geometry("360x400")
    okno.update()
    assert {w.winfo_manager() for w in widgety} == {"place"}
    assert all(w.winfo_x() + w.winfo_width() <= pasek.winfo_width() for w in widgety)

    okno.geometry("1100x400")
    okno.update()
    assert {w.winfo_manager() for w in widgety} == {"grid"}
    okno.destroy()


# --- Male okna, wysoka skala, dwuklik --------------------------------------

NAZWA_41 = "Przedsiębiorstwo Budowlane Kowalski i Syn"
NAZWA_73 = "Przedsiębiorstwo Produkcyjno-Handlowo-Usługowe Budownictwo Kowalski i Syn"


def _ustaw_skale(root, skala):
    dpi = ctk.ScalingTracker.get_window_dpi_scaling(root)
    ctk.set_window_scaling(skala / dpi)
    ctk.set_widget_scaling(skala / dpi)


@pytest.mark.parametrize("skala", [1.0, 1.5])
@pytest.mark.parametrize("modul_widoku, klasa", [("widok_faktur", "WidokFaktur"), ("widok_naleznosci", "WidokNaleznosci")])
def test_lista_w_oknie_900x600_nie_ucina_kolumn(
    root, ekran150, api, db_session, skala, modul_widoku, klasa
):
    import importlib

    from gui.windows.tabela import Tabela

    assert (len(NAZWA_41), len(NAZWA_73)) == (41, 73)
    for nazwa in (NAZWA_41, NAZWA_73):
        klient = factories.build_klient(db_session, nazwa=nazwa)
        faktura = factories.build_faktura(db_session, klient=klient)
        faktury_service.zmien_status_faktury(db_session, faktura.id, StatusFaktury.WYSTAWIONA)
    _ustaw_skale(root, skala)
    modul = importlib.import_module(f"gui.windows.{modul_widoku}")
    okno = ctk.CTkToplevel(root)
    okno.geometry("680x600+-3900+-3900")  # okno 900x600 minus pasek boczny
    widok = api(modul, klasa, okno)
    widok.pack(fill="both", expand=True)
    widok.odswiez()
    api.dokoncz()
    _ulozyc(okno)

    tabela = next(w for w in _widzety(widok) if isinstance(w, Tabela))
    canvas = tabela._parent_canvas
    assert len(tabela._wiersze) == 2
    komorki = [w for w in tabela.winfo_children() if isinstance(w, ctk.CTkLabel)]
    for komorka in komorki:
        assert komorka._label.winfo_reqwidth() <= komorka.winfo_width(), komorka.cget("text")
    indeks = [k for k, _e, _w in tabela.kolumny].index("klient")
    for wiersz in tabela._wiersze:
        komorka = wiersz[indeks]
        pokazane = " ".join(komorka.cget("text").split())
        if pokazane.endswith("…"):
            assert komorka.pelny_tekst in (NAZWA_41, NAZWA_73)
        else:
            assert pokazane in (NAZWA_41, NAZWA_73)

    # Wszystko widac od razu albo da sie do tego przewinac w poziomie.
    ostatnia = tabela._wiersze[0][-1]
    prawa_krawedz = canvas.winfo_rootx() + canvas.winfo_width()
    if ostatnia.winfo_rootx() + ostatnia.winfo_width() > prawa_krawedz + 1:
        assert tabela._pasek_poziomy.winfo_ismapped()
        canvas.xview_moveto(1.0)
        okno.update()
    assert ostatnia.winfo_rootx() + ostatnia.winfo_width() <= prawa_krawedz + 1


def test_jpk_przy_skali_200_da_sie_przewinac_do_generuj(root, ekran150, api):
    from gui.windows import panel_raportu_jpk

    _ustaw_skale(root, 2.0)
    okno = ctk.CTkToplevel(root)
    okno.geometry("640x320+-3900+-3900")
    panel = api(panel_raportu_jpk, "PanelRaportuJPK", okno)
    panel.pack(fill="both", expand=True)
    _ulozyc(okno)

    uwaga = panel._etykieta_uwagi
    assert uwaga.winfo_reqwidth() <= uwaga.master.winfo_width()
    assert uwaga.winfo_rootx() + uwaga.winfo_width() <= okno.winfo_rootx() + okno.winfo_width()
    canvas = next(w for w in _widzety(panel) if isinstance(w, geometria.PrzewijanaTresc))._parent_canvas
    canvas.yview_moveto(1.0)
    okno.update()
    _assert_widoczny(okno, panel._przycisk_generuj)


def test_dwuklik_i_nowa_faktura_otwieraja_jedno_okno(root, ekran150, monkeypatch):
    from gui.windows import widok_faktur

    otwarte = []
    widok = MagicMock(_klienci_wg_id={}, _otwarte_okno=None)
    wiersz = {"id": 1, "klient_id": 1}

    def okno_z_zaleglym_klikiem(*_a, **_k):
        # CTkToplevel obsluguje zalegle zdarzenia juz w konstruktorze.
        otwarte.append(ctk.CTkToplevel(root))
        if len(otwarte) == 1:
            widok_faktur.WidokFaktur._otworz_szczegoly(widok, wiersz)
            widok_faktur.WidokFaktur._otworz_formularz(widok)
        return otwarte[-1]

    monkeypatch.setattr(widok_faktur, "SzczegolyFaktury", okno_z_zaleglym_klikiem)
    monkeypatch.setattr(widok_faktur, "FormularzFaktury", okno_z_zaleglym_klikiem)

    for otworz in (
        lambda: widok_faktur.WidokFaktur._otworz_szczegoly(widok, wiersz),
        lambda: widok_faktur.WidokFaktur._otworz_szczegoly(widok, wiersz),
        lambda: widok_faktur.WidokFaktur._otworz_formularz(widok),
    ):
        otworz()
    assert len(otwarte) == 1

    otwarte[0].destroy()  # po zamknieciu mozna otworzyc nastepne
    widok_faktur.WidokFaktur._otworz_formularz(widok)
    assert len(otwarte) == 2


@pytest.mark.parametrize(
    "klasa, argumenty",
    [
        ("DialogWykonajBackup", (lambda: None,)),
        ("DialogWlaczAutomatycznyBackup", (lambda: None, lambda: None)),
    ],
)
def test_backup_z_dluga_sciezka_nie_zgniata_przycisku(root, ekran150, klasa, argumenty):
    from gui.windows import dialog_kopii_zapasowej

    sciezka = "C:\\Users\\Jan Kowalski\\OneDrive - Firma\\" + "Archiwum kopii zapasowych\\" * 8
    okno = getattr(dialog_kopii_zapasowej, klasa)(root, sciezka, *argumenty)
    _ulozyc(okno)

    _assert_na_ekranie(okno)
    _assert_widoczny(okno, okno._przycisk)


def _kontrast(root, pierwszy, drugi):
    def jasnosc(kolor):
        kanaly = [w / 65535 for w in root.winfo_rgb(kolor)]
        r, g, b = [k / 12.92 if k <= 0.04045 else ((k + 0.055) / 1.055) ** 2.4 for k in kanaly]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    jasny, ciemny = sorted((jasnosc(pierwszy), jasnosc(drugi)), reverse=True)
    return (jasny + 0.05) / (ciemny + 0.05)


@pytest.mark.parametrize("tryb", [0, 1])
def test_bialy_napis_na_przyciskach_ma_kontrast(root, tryb):
    from gui import styl

    for tlo in (
        styl.KOLOR_AKCENT, styl.KOLOR_AKCENT_HOVER,
        styl.KOLOR_BLAD_PRZYCISK, styl.KOLOR_OSTRZEZENIE_PRZYCISK,
    ):
        assert _kontrast(root, styl.KOLOR_TEKST_NA_AKCENCIE[tryb], tlo[tryb]) >= 4.5, tlo
    assert _kontrast(root, styl.KOLOR_LINK[tryb], styl.KOLOR_KARTA[tryb]) >= 4.5


def test_nieaktywny_przycisk_z_obrysem_ma_czytelny_napis(root):
    from gui import styl

    przycisk = ctk.CTkButton(
        root, text="Usuń tę firmę z listy profili", fg_color="transparent", border_width=1,
        text_color=styl.KOLOR_BLAD, state="disabled",
    )
    napis = przycisk._text_label
    assert _kontrast(root, napis.cget("fg"), napis.cget("bg")) >= 4.5
    przycisk.configure(state="normal")  # po wlaczeniu znow przezroczysty
    assert napis.cget("bg") == przycisk._apply_appearance_mode(przycisk._bg_color)
    assert napis.cget("fg") == przycisk._apply_appearance_mode(styl.KOLOR_BLAD)
    przycisk.destroy()


# --- Regresje od testera (1.3.2) -------------------------------------------


@pytest.mark.parametrize("skala", [1.0, 1.5])
@pytest.mark.parametrize("nazwa", [NAZWA_41, NAZWA_73])
@pytest.mark.parametrize(
    "modul_widoku, klasa",
    [("widok_faktur", "WidokFaktur"), ("widok_naleznosci", "WidokNaleznosci"),
     ("widok_ofert", "WidokOfert")],
)
def test_dane_wczytane_po_ulozeniu_okna_nie_sa_uciete(
    root, ekran150, api, db_session, skala, nazwa, modul_widoku, klasa
):
    """Jak w aplikacji: widok stoi juz na ekranie, dane przychodza pozniej."""
    import importlib

    from gui.windows.tabela import Tabela

    klient = factories.build_klient(db_session, nazwa=nazwa)
    for _ in range(3):
        faktura = factories.build_faktura(db_session, klient=klient)
        faktury_service.zmien_status_faktury(db_session, faktura.id, StatusFaktury.WYSTAWIONA)
        factories.build_oferta(db_session, klient=klient)
    _ustaw_skale(root, skala)
    modul = importlib.import_module(f"gui.windows.{modul_widoku}")
    okno = ctk.CTkToplevel(root)
    okno.geometry("680x600+-3900+-3900")
    widok = api(modul, klasa, okno)  # pusta kolejka = widok bez danych
    widok.pack(fill="both", expand=True)
    _ulozyc(okno)

    widok.odswiez()
    api.dokoncz()
    _ulozyc(okno)

    tabela = next(w for w in _widzety(widok) if isinstance(w, Tabela))
    assert tabela._wiersze
    for komorka in [w for w in tabela.winfo_children() if isinstance(w, ctk.CTkLabel)]:
        assert komorka._label.winfo_reqwidth() <= komorka.winfo_width(), komorka.cget("text")
    canvas = tabela._parent_canvas
    if tabela.winfo_reqwidth() > canvas.winfo_width() + 1:
        assert tabela._pasek_poziomy.winfo_ismapped()


def test_tabela_nie_zapamietuje_pomiaru_przed_ulozeniem(root, ekran150):
    from gui.windows.tabela import Tabela

    okno = ctk.CTkToplevel(root)
    okno.geometry("400x300+-3900+-3900")
    tabela = Tabela(okno, kolumny=[("a", "Numer", 1), ("b", "Klient", 2)], kolumna_skracana="b")
    tabela.pack(fill="both", expand=True)
    _ulozyc(okno)

    tabela.ustaw_dane([{"a": "FV/1/12/2026", "b": NAZWA_73}])
    tabela._dopasuj_kolumny()  # komorki maja jeszcze 1 px
    assert tabela._dopasowana_dla is None
    _ulozyc(okno)
    assert tabela._dopasowana_dla is not None
    assert tabela._wiersze[0][1].pelny_tekst == NAZWA_73


def test_zaznaczony_i_najechany_wiersz_maja_czytelne_statusy(root):
    from gui import styl

    for tryb in (0, 1):
        for tlo in (styl.KOLOR_WIERSZ_ZAZNACZONY, styl.KOLOR_WIERSZ_HOVER):
            for napis in (styl.KOLOR_BLAD, styl.KOLOR_SUKCES, styl.KOLOR_OSTRZEZENIE,
                          styl.KOLOR_TEKST_DRUGORZEDNY, styl.KOLOR_TEKST_GLOWNY):
                assert _kontrast(root, napis[tryb], tlo[tryb]) >= 4.5, (tryb, napis, tlo)


@pytest.mark.parametrize("tryb", ["Light", "Dark"])
@pytest.mark.parametrize(
    "modul, klasa, dane",
    [
        ("dialog_przypomnien_platnosci", "DialogPrzypomnienPlatnosci", []),
        ("dialog_zaleglych_cyklicznych", "DialogZaleglychCyklicznych", []),
    ],
)
def test_przycisk_wybrane_ma_kontrast(root, ekran150, tryb, modul, klasa, dane):
    import importlib

    ctk.set_appearance_mode(tryb)
    try:
        okno = getattr(importlib.import_module(f"gui.windows.{modul}"), klasa)(
            root, dane, lambda: None
        )
        _ulozyc(okno)
        przycisk = okno._przycisk_wybrane
        tlo = przycisk.cget("fg_color")
        if tlo == "transparent":
            tlo = przycisk._bg_color
        assert _kontrast(
            root,
            przycisk._text_label.cget("fg"),
            przycisk._apply_appearance_mode(tlo),
        ) >= 4.5
        okno.destroy()
    finally:
        ctk.set_appearance_mode("Light")


@pytest.mark.parametrize(
    "modul, klasa, dialog",
    [("panel_produktow", "PanelProduktow", "DialogImportuProduktow"),
     ("widok_klientow", "WidokKlientow", "DialogImportuKlientow")],
)
def test_import_csv_otwiera_jedno_okno(root, ekran150, monkeypatch, modul, klasa, dialog):
    import importlib

    modul = importlib.import_module(f"gui.windows.{modul}")
    otworz = getattr(modul, klasa)._otworz_import_csv
    widok = MagicMock(_otwarte_okno=None)
    otwarte = []

    def okno_z_zaleglymi_klikami(*_a, **_k):
        otwarte.append(ctk.CTkToplevel(root))
        if len(otwarte) == 1:
            for _ in range(20):
                otworz(widok)
        return otwarte[-1]

    monkeypatch.setattr(modul, dialog, okno_z_zaleglymi_klikami)
    for _ in range(50):
        otworz(widok)
    assert len(otwarte) == 1
    otwarte[0].destroy()
    otworz(widok)
    assert len(otwarte) == 2


@pytest.mark.parametrize("sciezka", [
    "C:\\Users\\Jan\\" + "a" * 237,
    "C:\\Users\\Jan Kowalski\\" + "Kopie zapasowe firmy\\" * 11,
])
@pytest.mark.parametrize(
    "klasa, argumenty",
    [("DialogWykonajBackup", (lambda: None,)),
     ("DialogWlaczAutomatycznyBackup", (lambda: None, lambda: None))],
)
def test_backup_200_procent_pola_i_blad_sa_widoczne(
    root, ekran150, sciezka, klasa, argumenty
):
    from gui.windows import dialog_kopii_zapasowej

    _ustaw_skale(root, 2.0)
    okno = getattr(dialog_kopii_zapasowej, klasa)(root, sciezka, *argumenty)
    _ulozyc(okno)
    _assert_na_ekranie(okno)
    _assert_widoczny(okno, okno._przycisk)

    okno._przycisk.invoke()  # puste haslo -> komunikat
    _ulozyc(okno)
    napis = okno._banner._etykieta
    _assert_widoczny(okno, napis)
    assert napis.winfo_reqwidth() <= napis.winfo_width()
    canvas = okno._tresc._parent_canvas
    for pole in (okno._pole_haslo, okno._pole_haslo2):
        canvas.yview_moveto(1.0)
        okno.update()
        _assert_widoczny(okno, pole)


def test_jpk_gotowosc_i_opcja_kwartalna_nie_sa_uciete(root, ekran150, api):
    from gui.windows import dialog_gotowosci_jpk, panel_raportu_jpk

    okno = ctk.CTkToplevel(root)
    okno.geometry("680x600+-3900+-3900")
    panel = api(panel_raportu_jpk, "PanelRaportuJPK", okno)
    panel.pack(fill="both", expand=True)
    panel._var_wariant.set("Kwartalny (JPK_V7K)")
    _ulozyc(okno)
    lista = next(
        w for w in _widzety(panel)
        if isinstance(w, ctk.CTkOptionMenu) and w.cget("variable") is panel._var_wariant
    )
    assert lista._text_label.winfo_reqwidth() <= lista._text_label.winfo_width()

    dialog = dialog_gotowosci_jpk.DialogGotowosciJPK(
        root,
        {"problemy": [{"numer": "FV/1/12/2026", "klient_nazwa": NAZWA_73 + " " + NAZWA_73,
                       "problem": "robocza"}]},
        lambda: None,
    )
    _ulozyc(dialog)
    for napis in [w for w in _widzety(dialog) if isinstance(w, ctk.CTkLabel) and w.winfo_ismapped()]:
        prawa = napis.winfo_rootx() + napis.winfo_width()
        assert napis._label.winfo_reqwidth() <= napis.winfo_width(), napis.cget("text")
        assert prawa <= dialog.winfo_rootx() + dialog.winfo_width(), napis.cget("text")


def test_za_dluga_sciezka_kopii_daje_czytelny_blad(tmp_path, monkeypatch):
    from gui import kopia_zapasowa as kz

    monkeypatch.setattr(kz, "_uruchom_pg_dump", lambda plik: plik.write_bytes(b"dump"))
    monkeypatch.setattr(kz, "_zbuduj_archiwum", lambda zip_, _d: zip_.write_bytes(b"zip"))
    oznaczone = []
    monkeypatch.setattr(kz, "_oznacz_wykonany_backup", lambda: oznaczone.append(1))

    def brak_sciezki(*_a, **_k):
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(kz, "open", brak_sciezki, raising=False)
    katalog = tmp_path / ("a" * 100) / ("b" * 100)
    monkeypatch.setattr(kz.Path, "mkdir", lambda *a, **k: None)
    with pytest.raises(kz.BladKopiiZapasowej, match="zbyt długa"):
        kz.wykonaj_backup(katalog, "haslo-testowe")
    with pytest.raises(kz.BladKopiiZapasowej, match="Nie udało się zapisać"):
        kz.wykonaj_backup(tmp_path, "haslo-testowe")
    assert not oznaczone


@pytest.mark.parametrize("skala", [1.5, 2.0])
@pytest.mark.parametrize("klasa, argumenty", [
    ("DialogWykonajBackup", (lambda: None,)),
    ("DialogWlaczAutomatycznyBackup", (lambda: None, lambda: None)),
])
def test_backup_pola_hasla_widoczne_bez_przewijania(root, ekran150, skala, klasa, argumenty):
    from gui.windows import dialog_kopii_zapasowej

    _ustaw_skale(root, skala)
    okno = getattr(dialog_kopii_zapasowej, klasa)(root, "C:\\Users\\Jan\\" + "a" * 237, *argumenty)
    _ulozyc(okno)
    # Poza ekranem canvas nie dostaje <Expose>, wiec sam nie narysuje tresci.
    canvas, ramka = okno._tresc._parent_canvas, okno._tresc._create_window_id
    for x in (1, 0):
        canvas.coords(ramka, x, 0)
        okno.update()
    for widget in (okno._pole_haslo, okno._pole_haslo2, okno._przycisk):
        _assert_widoczny(okno, widget)


@pytest.mark.parametrize("skala", [1.0, 1.5, 2.0])
def test_przywracanie_kopii_otwiera_sie_i_pokazuje_blad(root, ekran150, skala):
    from gui import styl
    from gui.windows import dialog_kopii_zapasowej

    _ustaw_skale(root, skala)
    okno = dialog_kopii_zapasowej.DialogPrzywrocBackup(root)
    _ulozyc(okno)

    _assert_na_ekranie(okno)
    _assert_widoczny(okno, okno._przycisk)
    assert okno._przycisk.cget("fg_color") == styl.KOLOR_BLAD_PRZYCISK

    okno._przycisk.invoke()  # bez pliku -> komunikat, nic nie jest przywracane
    _ulozyc(okno)
    _assert_widoczny(okno, okno._banner._etykieta)
    _assert_widoczny(okno, okno._przycisk)
    canvas = okno._tresc._parent_canvas
    canvas.yview_moveto(1.0)
    okno.update()
    _assert_widoczny(okno, okno._pole_haslo)



@pytest.mark.parametrize("skala", [1.0, 1.25, 1.5, 2.0])
def test_przywracanie_kopii_nie_ucina_ostrzezenia_i_nazwy_pliku(
    root, ekran150, monkeypatch, skala
):
    from gui.windows import dialog_kopii_zapasowej

    _ustaw_skale(root, skala)
    okno = dialog_kopii_zapasowej.DialogPrzywrocBackup(root)

    def narysuj():
        _ulozyc(okno)
        # Poza ekranem canvas nie dostaje <Expose>, wiec sam nie narysuje tresci.
        for x in (1, 0):
            okno._tresc._parent_canvas.coords(okno._tresc._create_window_id, x, 0)
            _ulozyc(okno)

    narysuj()

    def assert_caly(napis):
        assert napis._label.winfo_reqwidth() <= napis.winfo_width(), napis.cget("text")

    ostrzezenie = next(
        w for w in _widzety(okno)
        if isinstance(w, ctk.CTkLabel) and w.cget("text").startswith("UWAGA")
    )
    assert_caly(ostrzezenie)

    nazwa = "faktury_pro_backup_" + "Przedsiębiorstwo_" * 6 + "2026-12-25.fpbk"
    monkeypatch.setattr(
        dialog_kopii_zapasowej.filedialog, "askopenfilename", lambda **k: f"C:\\kopie\\{nazwa}"
    )
    okno._wybierz_plik()
    narysuj()

    skrocona = okno._etykieta_plik.cget("text")
    assert "…" in skrocona
    assert skrocona.startswith("faktury_pro") and skrocona.endswith("2026-12-25.fpbk")
    assert_caly(okno._etykieta_plik)
    assert okno._plik.name == nazwa  # skracany jest tylko napis

    monkeypatch.setattr(
        dialog_kopii_zapasowej.filedialog, "askopenfilename", lambda **k: "C:\\kopie\\krotka.fpbk"
    )
    okno._wybierz_plik()
    narysuj()
    assert okno._etykieta_plik.cget("text") == "krotka.fpbk"
