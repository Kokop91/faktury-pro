import requests

BASE_URL = "http://127.0.0.1:8000"
TIMEOUT_ODCZYT = 5.0
TIMEOUT_ZAPIS = 10.0
TIMEOUT_PDF = 30.0
# Import CSV (Faza 26) moze obejmowac setki wierszy przetwarzanych sekwencyjnie
# w jednym zadaniu - dluzszy timeout niz zwykly zapis pojedynczego rekordu.
TIMEOUT_IMPORT_CSV = 30.0


class ApiError(Exception):
    def __init__(self, komunikat: str, status_code: int | None = None):
        super().__init__(komunikat)
        self.komunikat = komunikat
        self.status_code = status_code


# Backstop dla pol, ktore NIE maja wlasnego field_validator z polskim
# komunikatem (patrz np. Field(max_length=...)/Field(gt=...) w app/schemas/) -
# bez tego uzytkownik nietechniczny widzialby surowy, angielski komunikat
# Pydantic (np. "String should have at most 255 characters"). Klucze to
# standardowe wartosci pola "type" w bledach walidacji Pydantic v2/FastAPI
# 422 (`blad["type"]`), niezalezne od tresci "msg" - stabilniejsze niz
# parsowanie tekstu komunikatu. Kazda funkcja dostaje `ctx` (slownik z
# ograniczeniem, np. {"max_length": 255}) i buduje z niego zdanie po polsku.
_SZABLONY_BLEDOW_WALIDACJI: dict = {
    "string_too_long": lambda ctx: f"może mieć maksymalnie {ctx.get('max_length')} znaków",
    "string_too_short": lambda ctx: f"musi mieć co najmniej {ctx.get('min_length')} znaków",
    "greater_than": lambda ctx: f"musi być większe niż {ctx.get('gt')}",
    "greater_than_equal": lambda ctx: f"musi być większe lub równe {ctx.get('ge')}",
    "less_than": lambda ctx: f"musi być mniejsze niż {ctx.get('lt')}",
    "less_than_equal": lambda ctx: f"musi być mniejsze lub równe {ctx.get('le')}",
    "missing": lambda ctx: "pole jest wymagane",
    "int_parsing": lambda ctx: "musi być liczbą całkowitą",
    "int_type": lambda ctx: "musi być liczbą całkowitą",
    "float_parsing": lambda ctx: "musi być liczbą",
    "float_type": lambda ctx: "musi być liczbą",
    "decimal_parsing": lambda ctx: "musi być liczbą",
    "string_type": lambda ctx: "musi być tekstem",
    "bool_parsing": lambda ctx: "musi być wartością tak/nie",
    "bool_type": lambda ctx: "musi być wartością tak/nie",
    "date_parsing": lambda ctx: "musi być poprawną datą",
    "date_from_datetime_parsing": lambda ctx: "musi być poprawną datą",
    "enum": lambda ctx: "nieprawidłowa wartość",
}


def _sformatuj_blad(odpowiedz: requests.Response) -> str:
    try:
        dane = odpowiedz.json()
    except ValueError:
        return f"Serwer zwrócił błąd ({odpowiedz.status_code})."

    detail = dane.get("detail") if isinstance(dane, dict) else None

    if isinstance(detail, str):
        return detail

    if isinstance(detail, list):
        komunikaty = []
        for blad in detail:
            if not isinstance(blad, dict):
                komunikaty.append(str(blad))
                continue

            szablon = _SZABLONY_BLEDOW_WALIDACJI.get(blad.get("type"))
            if szablon is not None:
                komunikat = szablon(blad.get("ctx") or {})
            else:
                komunikat = str(blad.get("msg", blad))
                # Pydantic v2 dokleja "Value error, " przed komunikatem z ValueError
                # rzucanym w field_validator/model_validator - usuwamy dla czytelnosci.
                if komunikat.startswith("Value error, "):
                    komunikat = komunikat[len("Value error, ") :]

            lokalizacja = [
                str(czesc) for czesc in blad.get("loc", []) if czesc != "body"
            ]
            if lokalizacja:
                komunikaty.append(f"{'.'.join(lokalizacja)}: {komunikat}")
            else:
                komunikaty.append(komunikat)
        if komunikaty:
            return "\n".join(komunikaty)

    return f"Serwer zwrócił błąd ({odpowiedz.status_code})."


def _wykonaj(metoda: str, sciezka: str, timeout: float, **kwargs) -> requests.Response:
    try:
        odpowiedz = requests.request(
            metoda, f"{BASE_URL}{sciezka}", timeout=timeout, **kwargs
        )
    except requests.exceptions.ConnectionError as e:
        raise ApiError(
            "Nie można połączyć się z serwerem aplikacji. "
            "Sprawdź, czy aplikacja działa poprawnie."
        ) from e
    except requests.exceptions.Timeout as e:
        raise ApiError(
            "Serwer aplikacji nie odpowiedział w wyznaczonym czasie."
        ) from e
    except requests.exceptions.RequestException as e:
        raise ApiError(f"Błąd komunikacji z serwerem aplikacji: {e}") from e

    if odpowiedz.status_code >= 400:
        raise ApiError(_sformatuj_blad(odpowiedz), status_code=odpowiedz.status_code)

    return odpowiedz


def pobierz_faktury(
    status: str | None = None,
    klient_id: int | None = None,
    skip: int = 0,
    limit: int = 200,
) -> list[dict]:
    parametry = {"skip": skip, "limit": limit}
    if status:
        parametry["status"] = status
    if klient_id is not None:
        parametry["klient_id"] = klient_id
    return _wykonaj(
        "GET", "/faktury", TIMEOUT_ODCZYT, params=parametry
    ).json()


def pobierz_fakture(faktura_id: int) -> dict:
    return _wykonaj("GET", f"/faktury/{faktura_id}", TIMEOUT_ODCZYT).json()


def pobierz_klientow(
    tylko_aktywni: bool = True,
    skip: int = 0,
    limit: int = 200,
    typ_kontrahenta: str | None = None,
) -> list[dict]:
    parametry = {"tylko_aktywni": tylko_aktywni, "skip": skip, "limit": limit}
    if typ_kontrahenta is not None:
        parametry["typ_kontrahenta"] = typ_kontrahenta
    return _wykonaj(
        "GET", "/klienci", TIMEOUT_ODCZYT, params=parametry
    ).json()


def pobierz_klienta(klient_id: int) -> dict:
    return _wykonaj("GET", f"/klienci/{klient_id}", TIMEOUT_ODCZYT).json()


def utworz_klienta(dane: dict) -> dict:
    return _wykonaj("POST", "/klienci", TIMEOUT_ZAPIS, json=dane).json()


def aktualizuj_klienta(klient_id: int, dane: dict) -> dict:
    return _wykonaj("PUT", f"/klienci/{klient_id}", TIMEOUT_ZAPIS, json=dane).json()


def usun_klienta(klient_id: int) -> None:
    # DELETE zwraca 204 bez tresci - nie wolno wolac .json() na tej odpowiedzi.
    _wykonaj("DELETE", f"/klienci/{klient_id}", TIMEOUT_ZAPIS)


def podglad_importu_klientow(wiersze: list[dict]) -> list[dict]:
    return _wykonaj(
        "POST", "/klienci/import/podglad", TIMEOUT_IMPORT_CSV, json=wiersze
    ).json()


def importuj_klientow(wiersze: list[dict]) -> list[dict]:
    return _wykonaj("POST", "/klienci/import", TIMEOUT_IMPORT_CSV, json=wiersze).json()


def utworz_fakture(dane: dict) -> dict:
    return _wykonaj("POST", "/faktury", TIMEOUT_ZAPIS, json=dane).json()


def aktualizuj_fakture(faktura_id: int, dane: dict) -> dict:
    return _wykonaj("PUT", f"/faktury/{faktura_id}", TIMEOUT_ZAPIS, json=dane).json()


def zmien_status_faktury(faktura_id: int, status: str) -> dict:
    return _wykonaj(
        "PATCH", f"/faktury/{faktura_id}/status", TIMEOUT_ZAPIS, json={"status": status}
    ).json()


def pobierz_pdf_faktury(faktura_id: int) -> bytes:
    return _wykonaj("GET", f"/faktury/{faktura_id}/pdf", TIMEOUT_PDF).content


def pobierz_platnosci_faktury(faktura_id: int) -> list[dict]:
    return _wykonaj(
        "GET", f"/faktury/{faktura_id}/platnosci", TIMEOUT_ODCZYT
    ).json()


def dodaj_platnosc(faktura_id: int, dane: dict) -> dict:
    return _wykonaj(
        "POST", f"/faktury/{faktura_id}/platnosci", TIMEOUT_ZAPIS, json=dane
    ).json()


def pobierz_naleznosci() -> dict:
    return _wykonaj("GET", "/faktury/naleznosci", TIMEOUT_ODCZYT).json()


def pobierz_oferty(
    status: str | None = None,
    klient_id: int | None = None,
    skip: int = 0,
    limit: int = 200,
) -> list[dict]:
    parametry = {"skip": skip, "limit": limit}
    if status:
        parametry["status"] = status
    if klient_id is not None:
        parametry["klient_id"] = klient_id
    return _wykonaj("GET", "/oferty", TIMEOUT_ODCZYT, params=parametry).json()


def pobierz_oferte(oferta_id: int) -> dict:
    return _wykonaj("GET", f"/oferty/{oferta_id}", TIMEOUT_ODCZYT).json()


def utworz_oferte(dane: dict) -> dict:
    return _wykonaj("POST", "/oferty", TIMEOUT_ZAPIS, json=dane).json()


def aktualizuj_oferte(oferta_id: int, dane: dict) -> dict:
    return _wykonaj("PUT", f"/oferty/{oferta_id}", TIMEOUT_ZAPIS, json=dane).json()


def zmien_status_oferty(oferta_id: int, status: str) -> dict:
    return _wykonaj(
        "PATCH", f"/oferty/{oferta_id}/status", TIMEOUT_ZAPIS, json={"status": status}
    ).json()


def wystaw_fakture_z_oferty(oferta_id: int) -> dict:
    return _wykonaj(
        "POST", f"/oferty/{oferta_id}/wystaw-fakture", TIMEOUT_ZAPIS
    ).json()


def pobierz_pdf_oferty(oferta_id: int) -> bytes:
    return _wykonaj("GET", f"/oferty/{oferta_id}/pdf", TIMEOUT_PDF).content


def pobierz_zamowienia_do_dostawcy(
    skip: int = 0,
    limit: int = 200,
    status: str | None = None,
    dostawca_id: int | None = None,
) -> list[dict]:
    parametry: dict = {"skip": skip, "limit": limit}
    if status is not None:
        parametry["status"] = status
    if dostawca_id is not None:
        parametry["dostawca_id"] = dostawca_id
    return _wykonaj(
        "GET", "/zamowienia-do-dostawcy", TIMEOUT_ODCZYT, params=parametry
    ).json()


def pobierz_zamowienie_do_dostawcy(zamowienie_id: int) -> dict:
    return _wykonaj(
        "GET", f"/zamowienia-do-dostawcy/{zamowienie_id}", TIMEOUT_ODCZYT
    ).json()


def utworz_zamowienie_do_dostawcy(dane: dict) -> dict:
    return _wykonaj("POST", "/zamowienia-do-dostawcy", TIMEOUT_ZAPIS, json=dane).json()


def aktualizuj_zamowienie_do_dostawcy(zamowienie_id: int, dane: dict) -> dict:
    return _wykonaj(
        "PUT", f"/zamowienia-do-dostawcy/{zamowienie_id}", TIMEOUT_ZAPIS, json=dane
    ).json()


def zmien_status_zamowienia_do_dostawcy(zamowienie_id: int, status: str) -> dict:
    return _wykonaj(
        "PATCH", f"/zamowienia-do-dostawcy/{zamowienie_id}/status", TIMEOUT_ZAPIS,
        json={"status": status},
    ).json()


def pobierz_pdf_zamowienia_do_dostawcy(zamowienie_id: int) -> bytes:
    return _wykonaj(
        "GET", f"/zamowienia-do-dostawcy/{zamowienie_id}/pdf", TIMEOUT_PDF
    ).content


def pobierz_produkty(
    tylko_aktywne: bool = True, skip: int = 0, limit: int = 200
) -> list[dict]:
    parametry = {"tylko_aktywne": tylko_aktywne, "skip": skip, "limit": limit}
    return _wykonaj("GET", "/produkty", TIMEOUT_ODCZYT, params=parametry).json()


def pobierz_produkt(produkt_id: int) -> dict:
    return _wykonaj("GET", f"/produkty/{produkt_id}", TIMEOUT_ODCZYT).json()


def utworz_produkt(dane: dict) -> dict:
    return _wykonaj("POST", "/produkty", TIMEOUT_ZAPIS, json=dane).json()


def podglad_importu_produktow(wiersze: list[dict]) -> list[dict]:
    return _wykonaj(
        "POST", "/produkty/import/podglad", TIMEOUT_IMPORT_CSV, json=wiersze
    ).json()


def importuj_produkty(wiersze: list[dict]) -> list[dict]:
    return _wykonaj("POST", "/produkty/import", TIMEOUT_IMPORT_CSV, json=wiersze).json()


def pobierz_historie_ruchow_produktu(produkt_id: int) -> list[dict]:
    return _wykonaj(
        "GET", f"/produkty/{produkt_id}/historia-ruchow", TIMEOUT_ODCZYT
    ).json()


def ustaw_koszt_zakupu_produktu(produkt_id: int, koszt_zakupu_grosze: int | None) -> dict:
    return _wykonaj(
        "PATCH",
        f"/produkty/{produkt_id}/koszt-zakupu",
        TIMEOUT_ZAPIS,
        json={"koszt_zakupu_grosze": koszt_zakupu_grosze},
    ).json()


def pobierz_magazyny(
    tylko_aktywne: bool = True, skip: int = 0, limit: int = 200
) -> list[dict]:
    parametry = {"tylko_aktywne": tylko_aktywne, "skip": skip, "limit": limit}
    return _wykonaj("GET", "/magazyny", TIMEOUT_ODCZYT, params=parametry).json()


def utworz_magazyn(dane: dict) -> dict:
    return _wykonaj("POST", "/magazyny", TIMEOUT_ZAPIS, json=dane).json()


def pobierz_dokumenty_magazynowe(
    typ: str | None = None,
    magazyn_id: int | None = None,
    data_od: str | None = None,
    data_do: str | None = None,
    faktura_powiazana_id: int | None = None,
    zamowienie_zrodlowe_id: int | None = None,
    skip: int = 0,
    limit: int = 200,
) -> list[dict]:
    parametry: dict = {"skip": skip, "limit": limit}
    if typ:
        parametry["typ"] = typ
    if magazyn_id is not None:
        parametry["magazyn_id"] = magazyn_id
    if data_od:
        parametry["data_od"] = data_od
    if data_do:
        parametry["data_do"] = data_do
    if faktura_powiazana_id is not None:
        parametry["faktura_powiazana_id"] = faktura_powiazana_id
    if zamowienie_zrodlowe_id is not None:
        parametry["zamowienie_zrodlowe_id"] = zamowienie_zrodlowe_id
    return _wykonaj(
        "GET", "/dokumenty-magazynowe", TIMEOUT_ODCZYT, params=parametry
    ).json()


def pobierz_dokument_magazynowy(dokument_id: int) -> dict:
    return _wykonaj(
        "GET", f"/dokumenty-magazynowe/{dokument_id}", TIMEOUT_ODCZYT
    ).json()


def utworz_dokument_magazynowy(dane: dict) -> dict:
    return _wykonaj(
        "POST", "/dokumenty-magazynowe", TIMEOUT_ZAPIS, json=dane
    ).json()


def aktualizuj_dokument_magazynowy(dokument_id: int, dane: dict) -> dict:
    return _wykonaj(
        "PUT", f"/dokumenty-magazynowe/{dokument_id}", TIMEOUT_ZAPIS, json=dane
    ).json()


def pobierz_pdf_dokumentu_magazynowego(dokument_id: int) -> bytes:
    return _wykonaj(
        "GET", f"/dokumenty-magazynowe/{dokument_id}/pdf", TIMEOUT_PDF
    ).content


def zatwierdz_dokument_magazynowy(dokument_id: int) -> dict:
    return _wykonaj(
        "POST", f"/dokumenty-magazynowe/{dokument_id}/zatwierdz", TIMEOUT_ZAPIS
    ).json()


def pobierz_stany_magazynowe(magazyn_id: int | None = None) -> list[dict]:
    parametry = {}
    if magazyn_id is not None:
        parametry["magazyn_id"] = magazyn_id
    return _wykonaj(
        "GET", "/stany-magazynowe", TIMEOUT_ODCZYT, params=parametry
    ).json()


def pobierz_inwentaryzacje(
    magazyn_id: int | None = None,
    status: str | None = None,
    skip: int = 0,
    limit: int = 200,
) -> list[dict]:
    parametry: dict = {"skip": skip, "limit": limit}
    if magazyn_id is not None:
        parametry["magazyn_id"] = magazyn_id
    if status:
        parametry["status"] = status
    return _wykonaj(
        "GET", "/inwentaryzacje", TIMEOUT_ODCZYT, params=parametry
    ).json()


def pobierz_inwentaryzacje_szczegoly(inwentaryzacja_id: int) -> dict:
    return _wykonaj(
        "GET", f"/inwentaryzacje/{inwentaryzacja_id}", TIMEOUT_ODCZYT
    ).json()


def utworz_inwentaryzacje(magazyn_id: int) -> dict:
    return _wykonaj(
        "POST", "/inwentaryzacje", TIMEOUT_ZAPIS, json={"magazyn_id": magazyn_id}
    ).json()


def zapisz_pozycje_inwentaryzacji(inwentaryzacja_id: int, pozycje: list[dict]) -> dict:
    return _wykonaj(
        "PUT",
        f"/inwentaryzacje/{inwentaryzacja_id}/pozycje",
        TIMEOUT_ZAPIS,
        json={"pozycje": pozycje},
    ).json()


def zamknij_inwentaryzacje(inwentaryzacja_id: int) -> dict:
    return _wykonaj(
        "POST", f"/inwentaryzacje/{inwentaryzacja_id}/zamknij", TIMEOUT_ZAPIS
    ).json()


def pobierz_raport_historii_ruchow(
    magazyn_id: int | None = None,
    data_od: str | None = None,
    data_do: str | None = None,
) -> list[dict]:
    parametry: dict = {}
    if magazyn_id is not None:
        parametry["magazyn_id"] = magazyn_id
    if data_od:
        parametry["data_od"] = data_od
    if data_do:
        parametry["data_do"] = data_do
    return _wykonaj(
        "GET", "/raporty/historia-ruchow", TIMEOUT_ODCZYT, params=parametry
    ).json()


def pobierz_raport_ponizej_minimum(magazyn_id: int | None = None) -> list[dict]:
    parametry: dict = {}
    if magazyn_id is not None:
        parametry["magazyn_id"] = magazyn_id
    return _wykonaj(
        "GET", "/raporty/ponizej-minimum", TIMEOUT_ODCZYT, params=parametry
    ).json()


def sprawdz_gotowosc_jpk(rok: int, miesiac: int) -> dict:
    return _wykonaj(
        "GET",
        "/raporty/jpk-v7/sprawdz",
        TIMEOUT_ODCZYT,
        params={"rok": rok, "miesiac": miesiac},
    ).json()


def pobierz_jpk_v7(rok: int, miesiac: int, wariant: str) -> bytes:
    return _wykonaj(
        "GET",
        "/raporty/jpk-v7",
        TIMEOUT_PDF,
        params={"rok": rok, "miesiac": miesiac, "wariant": wariant},
    ).content


def pobierz_dashboard() -> dict:
    return _wykonaj("GET", "/dashboard", TIMEOUT_ODCZYT).json()


def pobierz_firme() -> dict:
    return _wykonaj("GET", "/firma", TIMEOUT_ODCZYT).json()


def utworz_firme(dane: dict) -> dict:
    return _wykonaj("POST", "/firma", TIMEOUT_ZAPIS, json=dane).json()


def aktualizuj_firme(dane: dict) -> dict:
    return _wykonaj("PUT", "/firma", TIMEOUT_ZAPIS, json=dane).json()


def pobierz_urzedy_skarbowe() -> list[dict]:
    return _wykonaj("GET", "/firma/urzedy-skarbowe", TIMEOUT_ODCZYT).json()


# -- integracje zewnetrzne (Faza 14: GUS, NBP, biala lista VAT) --------------
# Wywolania zewnetrznych API (przez backend) moga trwac dluzej niz lokalne
# zapytania do wlasnego serwera - stad wlasny, dluzszy timeout.
TIMEOUT_INTEGRACJA = 15.0


# Panel "Sprawdz integracje" (patrz app/services/integracje_status_service.py)
# woła NBP + Biala Lista + GUS + pelny cykl uwierzytelnienia KSeF SEKWENCYJNIE
# w jednym zadaniu backendu - stad wlasny, znacznie dluzszy timeout niz
# pojedyncze wywolania ponizej (KSeF samo w sobie ma TIMEOUT_KSEF=45s przy
# odpytywaniu statusu, patrz nizej).
TIMEOUT_STATUS_INTEGRACJI = 90.0


def sprawdz_status_integracji() -> list[dict]:
    return _wykonaj("GET", "/integracje/status", TIMEOUT_STATUS_INTEGRACJI).json()


def pobierz_ustawienia_gus() -> dict:
    return _wykonaj("GET", "/integracje/gus/ustawienia", TIMEOUT_ODCZYT).json()


def zapisz_ustawienia_gus(dane: dict) -> dict:
    return _wykonaj(
        "PUT", "/integracje/gus/ustawienia", TIMEOUT_ZAPIS, json=dane
    ).json()


def szukaj_w_gus(nip: str) -> dict:
    return _wykonaj(
        "GET", "/integracje/gus/szukaj", TIMEOUT_INTEGRACJA, params={"nip": nip}
    ).json()


def pobierz_kurs_nbp(waluta: str, data_wystawienia: str) -> dict:
    return _wykonaj(
        "GET",
        "/integracje/nbp/kurs",
        TIMEOUT_INTEGRACJA,
        params={"waluta": waluta, "data_wystawienia": data_wystawienia},
    ).json()


def sprawdz_biala_liste(
    nip: str,
    numer_konta: str | None = None,
    klient_id: int | None = None,
    faktura_id: int | None = None,
) -> dict:
    dane = {"nip": nip}
    if numer_konta:
        dane["numer_konta"] = numer_konta
    if klient_id is not None:
        dane["klient_id"] = klient_id
    if faktura_id is not None:
        dane["faktura_id"] = faktura_id
    return _wykonaj(
        "POST", "/integracje/biala-lista/sprawdz", TIMEOUT_INTEGRACJA, json=dane
    ).json()


def historia_bialej_listy_klienta(klient_id: int) -> list[dict]:
    return _wykonaj(
        "GET", f"/integracje/biala-lista/klient/{klient_id}", TIMEOUT_ODCZYT
    ).json()


def historia_bialej_listy_faktury(faktura_id: int) -> list[dict]:
    return _wykonaj(
        "GET", f"/integracje/biala-lista/faktura/{faktura_id}", TIMEOUT_ODCZYT
    ).json()


# -- faktury cykliczne (Faza 15) ---------------------------------------------


def pobierz_szablony_cykliczne(tylko_aktywne: bool = False) -> list[dict]:
    return _wykonaj(
        "GET",
        "/faktury-cykliczne",
        TIMEOUT_ODCZYT,
        params={"tylko_aktywne": tylko_aktywne},
    ).json()


def pobierz_szablon_cykliczny(szablon_id: int) -> dict:
    return _wykonaj("GET", f"/faktury-cykliczne/{szablon_id}", TIMEOUT_ODCZYT).json()


def utworz_szablon_cykliczny(dane: dict) -> dict:
    return _wykonaj("POST", "/faktury-cykliczne", TIMEOUT_ZAPIS, json=dane).json()


def aktualizuj_szablon_cykliczny(szablon_id: int, dane: dict) -> dict:
    return _wykonaj(
        "PUT", f"/faktury-cykliczne/{szablon_id}", TIMEOUT_ZAPIS, json=dane
    ).json()


def zmien_status_szablonu_cyklicznego(szablon_id: int, status: str) -> dict:
    return _wykonaj(
        "PATCH",
        f"/faktury-cykliczne/{szablon_id}/status",
        TIMEOUT_ZAPIS,
        json={"status": status},
    ).json()


def historia_faktur_szablonu(szablon_id: int) -> list[dict]:
    return _wykonaj(
        "GET", f"/faktury-cykliczne/{szablon_id}/faktury", TIMEOUT_ODCZYT
    ).json()


def pobierz_zalegle_faktury_cykliczne() -> list[dict]:
    return _wykonaj("GET", "/faktury-cykliczne/zalegle", TIMEOUT_ODCZYT).json()


def generuj_faktury_cykliczne(pozycje: list[dict] | None = None) -> list[dict]:
    """`pozycje`: lista {"szablon_id": int, "okres": "RRRR-MM-DD"} do
    wygenerowania, albo None - wtedy generowane sa WSZYSTKIE aktualnie
    zalegle terminy wszystkich aktywnych szablonow."""
    dane = {"pozycje": pozycje} if pozycje is not None else {}
    return _wykonaj(
        "POST", "/faktury-cykliczne/generuj", TIMEOUT_ZAPIS, json=dane
    ).json()


# -- integracja KSeF (Faza 12A) -----------------------------------------------
# Pelny cykl uwierzytelnienia (challenge -> szyfrowanie -> ksef-token ->
# odpytywanie statusu -> redeem) moze potrwac dluzej niz zwykle wywolanie -
# stad wlasny, dluzszy timeout.
TIMEOUT_KSEF = 45.0


def pobierz_ustawienia_ksef() -> dict:
    return _wykonaj("GET", "/ksef/ustawienia", TIMEOUT_ODCZYT).json()


def zapisz_ustawienia_ksef(dane: dict) -> dict:
    return _wykonaj("PUT", "/ksef/ustawienia", TIMEOUT_ZAPIS, json=dane).json()


def testuj_polaczenie_ksef() -> dict:
    return _wykonaj("POST", "/ksef/testuj-polaczenie", TIMEOUT_KSEF).json()


# -- wysylka faktur do KSeF (Faza 12B) ---------------------------------------
# Sesja interaktywna (uwierzytelnienie + otwarcie sesji + wysylka + zamkniecie
# + odpytywanie statusu) moze potrwac jeszcze dluzej niz sam test polaczenia.
TIMEOUT_KSEF_WYSYLKA = 90.0


def _wykonaj_ksef(sciezka: str, timeout: float, **kwargs) -> requests.Response:
    """Przekroczenie czasu po stronie GUI nie przerywa pracy serwera - komunikat
    musi to mowic, zeby uzytkownik nie uznal wysylki za nieudana."""
    try:
        return _wykonaj("POST", sciezka, timeout, **kwargs)
    except ApiError as e:
        if not isinstance(e.__cause__, requests.exceptions.Timeout):
            raise
        raise ApiError(
            "Operacja KSeF trwa dłużej niż zwykle i może nadal być w toku. Nie wysyłaj "
            "ponownie: odczekaj kilka minut i użyj „Sprawdź status KSeF” w szczegółach faktury."
        ) from e


def wyslij_fakture_do_ksef(faktura_id: int) -> dict:
    return _wykonaj_ksef(f"/faktury/{faktura_id}/ksef/wyslij", TIMEOUT_KSEF_WYSYLKA).json()


def sprawdz_status_ksef(faktura_id: int) -> dict:
    return _wykonaj_ksef(f"/faktury/{faktura_id}/ksef/sprawdz-status", TIMEOUT_KSEF_WYSYLKA).json()


def pobierz_upo_faktury(faktura_id: int) -> bytes:
    return _wykonaj("GET", f"/faktury/{faktura_id}/ksef/upo", TIMEOUT_ODCZYT).content


# Wysylka zbiorcza (Faza 12D) to jedno wywolanie HTTP obslugujace wiele faktur
# po kolei (wspolne uwierzytelnienie) - timeout musi obejmowac cala paczke,
# stad znaczaco dluzszy niz pojedyncza wysylka.
TIMEOUT_KSEF_WYSYLKA_ZBIORCZA = 300.0


def wyslij_faktury_zbiorczo(faktura_ids: list[int]) -> list[dict]:
    return _wykonaj_ksef(
        "/faktury/ksef/wyslij-zbiorczo",
        TIMEOUT_KSEF_WYSYLKA_ZBIORCZA,
        json={"faktura_ids": faktura_ids},
    ).json()


# -- dokumenty kosztowe / odbior faktur zakupowych z KSeF (Faza 12C) ---------
# Sprawdzenie KSeF to pelny cykl uwierzytelnienia + zapytanie(a) o metadane +
# pobranie tresci kazdej nowej faktury - moze potrwac dluzej niz zwykle
# wywolanie, podobnie jak wysylka (patrz TIMEOUT_KSEF_WYSYLKA).
TIMEOUT_KSEF_KOSZTY = 90.0


def pobierz_nowe_koszty_ksef() -> dict:
    return _wykonaj("POST", "/ksef/pobierz-koszty", TIMEOUT_KSEF_KOSZTY).json()


def pobierz_dokumenty_kosztowe(
    status: str | None = None,
    data_od: str | None = None,
    data_do: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> list[dict]:
    parametry: dict = {"skip": skip, "limit": limit}
    if status:
        parametry["status"] = status
    if data_od:
        parametry["data_od"] = data_od
    if data_do:
        parametry["data_do"] = data_do
    return _wykonaj("GET", "/dokumenty-kosztowe", TIMEOUT_ODCZYT, params=parametry).json()


def liczba_nowych_dokumentow_kosztowych() -> int:
    return _wykonaj("GET", "/dokumenty-kosztowe/liczba-nowych", TIMEOUT_ODCZYT).json()["liczba_nowych"]


def pobierz_koszty_reczne(
    data_od: str | None = None,
    data_do: str | None = None,
    skip: int = 0,
    limit: int = 200,
) -> list[dict]:
    parametry: dict = {"skip": skip, "limit": limit}
    if data_od:
        parametry["data_od"] = data_od
    if data_do:
        parametry["data_do"] = data_do
    return _wykonaj("GET", "/koszty-reczne", TIMEOUT_ODCZYT, params=parametry).json()


def utworz_koszt_reczny(dane: dict) -> dict:
    return _wykonaj("POST", "/koszty-reczne", TIMEOUT_ZAPIS, json=dane).json()


def aktualizuj_koszt_reczny(koszt_id: int, dane: dict) -> dict:
    return _wykonaj("PUT", f"/koszty-reczne/{koszt_id}", TIMEOUT_ZAPIS, json=dane).json()


def usun_koszt_reczny(koszt_id: int) -> None:
    _wykonaj("DELETE", f"/koszty-reczne/{koszt_id}", TIMEOUT_ZAPIS)


def pobierz_marze(rok: int, miesiac: int | None, wariant: str) -> dict:
    parametry: dict = {"rok": rok, "wariant": wariant}
    if miesiac is not None:
        parametry["miesiac"] = miesiac
    return _wykonaj("GET", "/rentownosc/marza", TIMEOUT_ODCZYT, params=parametry).json()


def pobierz_rentownosc_produktow(rok: int, miesiac: int | None, wariant: str) -> list[dict]:
    parametry: dict = {"rok": rok, "wariant": wariant}
    if miesiac is not None:
        parametry["miesiac"] = miesiac
    return _wykonaj("GET", "/rentownosc/produkty", TIMEOUT_ODCZYT, params=parametry).json()


def pobierz_prognoze_wplywow() -> dict:
    return _wykonaj("GET", "/rentownosc/prognoza-wplywow", TIMEOUT_ODCZYT).json()


def pobierz_dokument_kosztowy(dokument_id: int) -> dict:
    return _wykonaj("GET", f"/dokumenty-kosztowe/{dokument_id}", TIMEOUT_ODCZYT).json()


def zmien_status_dokumentu_kosztowego(dokument_id: int, status: str) -> dict:
    return _wykonaj(
        "PATCH", f"/dokumenty-kosztowe/{dokument_id}/status", TIMEOUT_ZAPIS, json={"status": status}
    ).json()


# -- konfiguracja poczty SMTP (Faza 23) ---------------------------------------
TIMEOUT_EMAIL = 20.0


def pobierz_ustawienia_email() -> dict:
    return _wykonaj("GET", "/email/ustawienia", TIMEOUT_ODCZYT).json()


def zapisz_ustawienia_email(dane: dict) -> dict:
    return _wykonaj("PUT", "/email/ustawienia", TIMEOUT_ZAPIS, json=dane).json()


def testuj_polaczenie_email() -> dict:
    return _wykonaj("POST", "/email/testuj-polaczenie", TIMEOUT_EMAIL).json()


# -- przypomnienia o platnosciach (Faza 23) -----------------------------------
# Wysylka moze obejmowac wiele pozycji naraz (kazda to osobne polaczenie SMTP) -
# stad dluzszy timeout niz pojedyncze wywolanie.
TIMEOUT_PRZYPOMNIENIA_WYSYLKA = 60.0


def pobierz_przypomnienia_do_wyslania() -> list[dict]:
    return _wykonaj("GET", "/przypomnienia/do-wyslania", TIMEOUT_ODCZYT).json()


def wyslij_przypomnienia(pozycje: list[dict]) -> list[dict]:
    return _wykonaj(
        "POST", "/przypomnienia/wyslij", TIMEOUT_PRZYPOMNIENIA_WYSYLKA, json={"pozycje": pozycje}
    ).json()


def pobierz_historie_przypomnien_faktury(faktura_id: int) -> list[dict]:
    return _wykonaj(
        "GET", f"/faktury/{faktura_id}/przypomnienia", TIMEOUT_ODCZYT
    ).json()


# -- swiadomosc wersji i sprawdzanie aktualizacji -----------------------------
# Backend sam czeka az TIMEOUT_S (5s, app/services/aktualizacje_service.py) na
# odpowiedz z GitHub - wlasny timeout GUI musi miec zapas ponad to, inaczej
# GUI moglby przerwac polaczenie tuz przed tym, jak backend i tak zaraz
# odpowie (ten sam wzorzec zapasu co TIMEOUT_INTEGRACJA wyzej).
TIMEOUT_AKTUALIZACJE = 10.0


def sprawdz_aktualizacje() -> dict:
    return _wykonaj("GET", "/aktualizacje/sprawdz", TIMEOUT_AKTUALIZACJE).json()


# -- historia zmian (Faza 30) --------------------------------------------------


def pobierz_historie_zmian(typ_dokumentu: str, dokument_id: int) -> list[dict]:
    return _wykonaj(
        "GET",
        "/historia-zmian",
        TIMEOUT_ODCZYT,
        params={"typ_dokumentu": typ_dokumentu, "dokument_id": dokument_id},
    ).json()


# -- budowy (Faza 31) ----------------------------------------------------------


def pobierz_budowy(
    fraza: str | None = None, tylko_aktywne: bool = True, skip: int = 0, limit: int = 50
) -> list[dict]:
    parametry = {"tylko_aktywne": tylko_aktywne, "skip": skip, "limit": limit}
    if fraza:
        parametry["fraza"] = fraza
    return _wykonaj("GET", "/budowy", TIMEOUT_ODCZYT, params=parametry).json()


def pobierz_budowe(budowa_id: int) -> dict:
    return _wykonaj("GET", f"/budowy/{budowa_id}", TIMEOUT_ODCZYT).json()


def pobierz_podsumowanie_budowy(budowa_id: int) -> dict:
    return _wykonaj("GET", f"/budowy/{budowa_id}/podsumowanie", TIMEOUT_ODCZYT).json()


def utworz_budowe(dane: dict) -> dict:
    return _wykonaj("POST", "/budowy", TIMEOUT_ZAPIS, json=dane).json()


def aktualizuj_budowe(budowa_id: int, dane: dict) -> dict:
    return _wykonaj("PUT", f"/budowy/{budowa_id}", TIMEOUT_ZAPIS, json=dane).json()


def usun_budowe(budowa_id: int) -> None:
    _wykonaj("DELETE", f"/budowy/{budowa_id}", TIMEOUT_ZAPIS)


# -- wysylka dokumentow mailem (Faza 31) ---------------------------------------


def wyslij_fakture_email(faktura_id: int, adres_do: str | None = None) -> dict:
    return _wykonaj(
        "POST", f"/faktury/{faktura_id}/email/wyslij", TIMEOUT_ZAPIS, json={"adres_do": adres_do}
    ).json()


def wyslij_oferte_email(oferta_id: int, adres_do: str | None = None) -> dict:
    return _wykonaj(
        "POST", f"/oferty/{oferta_id}/email/wyslij", TIMEOUT_ZAPIS, json={"adres_do": adres_do}
    ).json()


def wyslij_dokument_magazynowy_email(dokument_id: int, adres_do: str | None = None) -> dict:
    return _wykonaj(
        "POST", f"/dokumenty-magazynowe/{dokument_id}/email/wyslij", TIMEOUT_ZAPIS,
        json={"adres_do": adres_do},
    ).json()


def wyslij_zamowienie_email(zamowienie_id: int, adres_do: str | None = None) -> dict:
    return _wykonaj(
        "POST", f"/zamowienia-do-dostawcy/{zamowienie_id}/email/wyslij", TIMEOUT_ZAPIS,
        json={"adres_do": adres_do},
    ).json()


# -- globalna wyszukiwarka (Faza 31/32) ----------------------------------------


def wyszukaj(fraza: str) -> dict:
    return _wykonaj("GET", "/wyszukiwanie", TIMEOUT_ODCZYT, params={"fraza": fraza}).json()
