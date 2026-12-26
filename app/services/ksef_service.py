import base64
import logging
import os
import threading
import time
from collections import Counter
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation

import requests
from cryptography.hazmat.primitives import hashes, padding as sym_padding
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.x509 import load_der_x509_certificate
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Faktura, Klient, StatusFaktury, StatusKsef
from app.services import firma as firma_service
from app.services.ksef_fa3_builder import (
    Fa3WalidacjaError,
    KsefKwalifikowalnoscError,
    sha256_base64,
    waliduj_fa3_xml,
    zbuduj_fa3_xml,
)
from app.services.ksef_qr import dane_z_xml, kwota_brutto_z_xml
from app.services.ksef_ustawienia import pobierz_dane_polaczenia_ksef

logger = logging.getLogger(__name__)

# Adresy bazowe API KSeF 2.0 - zweryfikowane 2026-07-15 wprost z oficjalnego
# repozytorium Ministerstwa Finansow (github.com/CIRFMF/ksef-api, plik
# srodowiska.md, tabela srodowisk aktualna na 16.03.2026).
# TESTOWE: host + sciezka "/v2" potwierdzone bezposrednio z pola "servers"
# pobranego live z https://api-test.ksef.mf.gov.pl/docs/v2/openapi.json.
# PRODUKCYJNE: host "api.ksef.mf.gov.pl" potwierdzony wprost w srodowiska.md
# (kolumna "Dokumentacja API": https://api.ksef.mf.gov.pl/docs/v2); sam
# przyrostek "/v2" (a nie np. "/api/v2") wyprowadzony przez analoge do
# potwierdzonego wzorca TESTOWEGO, bo produkcyjny openapi.json nie byl
# niezaleznie pobrany. Jesli pierwszy test polaczenia produkcyjnego zwroci
# 404 zaraz na starcie (GET /security/public-key-certificates), to sygnal,
# ze ten przyrostek wymaga korekty - zglos to.
ADRESY_BAZOWE = {
    "testowe": "https://api-test.ksef.mf.gov.pl/v2",
    "produkcyjne": "https://api.ksef.mf.gov.pl/v2",
}

TIMEOUT_S = 15.0
LIMIT_OCZEKIWANIA_S = 30.0
ODSTEP_ODPYTYWANIA_S = 1.5

# Status faktury w sesji interaktywnej moze potrwac dluzej niz uwierzytelnienie
# (asynchroniczna weryfikacja XML + semantyki, patrz faktury/weryfikacja-faktury.md) -
# stad wlasny, dluzszy limit odpytywania.
LIMIT_OCZEKIWANIA_FAKTURY_S = 60.0

# Kody statusu faktury w sesji interaktywnej (SessionInvoiceStatusResponse.status.code) -
# zweryfikowane wprost z opisu pola w openapi.json srodowiska testowego 2026-07-15.
KOD_STATUSU_FAKTURY_W_TOKU = frozenset({100, 150})
KOD_STATUSU_FAKTURY_SUKCES = 200
KOD_STATUSU_FAKTURY_DUPLIKAT = 440
# SessionStatusResponse.status.code - openapi.json srodowiska testowego, 2026-12-24.
KOD_STATUSU_SESJI_BEZ_FAKTUR = 440


class KsefBlad(Exception):
    def __init__(self, komunikat: str, *, http_status: int | None = None):
        super().__init__(komunikat)
        self.komunikat = komunikat
        self.http_status = http_status

    @property
    def jednoznaczna_odmowa(self) -> bool:
        """KSeF odpowiedzial 4xx, wiec zadania na pewno nie przyjal. Brak
        odpowiedzi, timeout (408) i 5xx zostawiaja wynik nieznany."""
        return (
            self.http_status is not None
            and 400 <= self.http_status < 500
            and self.http_status != 408
        )


def _adres_bazowy(srodowisko: str) -> str:
    return ADRESY_BAZOWE[srodowisko]


def _srodowisko_adresu(base_url: str) -> str:
    return next(nazwa for nazwa, adres in ADRESY_BAZOWE.items() if adres == base_url)


def _opisz_blad_http(odpowiedz: requests.Response) -> str:
    try:
        dane = odpowiedz.json()
    except ValueError:
        return f"KSeF zwrócił nieoczekiwaną odpowiedź (HTTP {odpowiedz.status_code})."

    wyjatek = dane.get("exception") if isinstance(dane, dict) else None
    if isinstance(wyjatek, dict):
        lista = wyjatek.get("exceptionDetailList") or []
        opisy = [
            str(w.get("exceptionDescription", "")).strip()
            for w in lista
            if w.get("exceptionDescription")
        ]
        if opisy:
            return "; ".join(opisy)

    return f"KSeF zwrócił błąd (HTTP {odpowiedz.status_code})."


def _wywolaj(metoda: str, url: str, **kwargs) -> requests.Response:
    try:
        odpowiedz = requests.request(metoda, url, timeout=TIMEOUT_S, **kwargs)
    except requests.exceptions.RequestException as e:
        raise KsefBlad(f"Brak połączenia z serwerem KSeF: {e}") from e

    if odpowiedz.status_code >= 400:
        raise KsefBlad(_opisz_blad_http(odpowiedz), http_status=odpowiedz.status_code)

    return odpowiedz


def _pobierz_klucz_szyfrowania(base_url: str, usage: str) -> tuple[str, str]:
    """Zwraca (certyfikat_der_b64, publicKeyId) klucza publicznego KSeF o
    podanym przeznaczeniu (`usage` = "KsefTokenEncryption" przy uwierzytelnianiu
    tokenem, "SymmetricKeyEncryption" przy szyfrowaniu faktury w sesji
    interaktywnej), patrz GET /security/public-key-certificates."""
    odpowiedz = _wywolaj("GET", f"{base_url}/security/public-key-certificates")
    certyfikaty = odpowiedz.json()
    for cert in certyfikaty:
        if usage in (cert.get("usage") or []):
            return cert["certificate"], cert["publicKeyId"]
    raise KsefBlad(f"KSeF nie zwrócił klucza publicznego do szyfrowania ({usage}).")


def _szyfruj_rsa_oaep_sha256(tresc: bytes, certyfikat_der_b64: str) -> str:
    certyfikat = load_der_x509_certificate(base64.b64decode(certyfikat_der_b64))
    klucz_publiczny = certyfikat.public_key()
    szyfrogram = klucz_publiczny.encrypt(
        tresc,
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None,
        ),
    )
    return base64.b64encode(szyfrogram).decode("ascii")


def _uwierzytelnij_tokenem(base_url: str, token: str, nip: str) -> str:
    """Pelny cykl uwierzytelnienia tokenem KSeF: challenge, zaszyfrowanie
    tokena, /auth/ksef-token, odpytywanie statusu, /auth/token/redeem. Zwraca
    swiezy `authenticationToken` (tymczasowy JWT operacji uwierzytelnienia,
    NIE accessToken) wraz z numerem referencyjnym - do uzycia w
    _uzyskaj_access_token pon izej. Rzuca KsefBlad przy kazdym niepowodzeniu."""
    certyfikat_der_b64, public_key_id = _pobierz_klucz_szyfrowania(
        base_url, "KsefTokenEncryption"
    )

    challenge_odp = _wywolaj("POST", f"{base_url}/auth/challenge").json()
    challenge = challenge_odp["challenge"]
    timestamp_ms = challenge_odp["timestampMs"]

    encrypted_token = _szyfruj_rsa_oaep_sha256(
        f"{token}|{timestamp_ms}".encode("utf-8"), certyfikat_der_b64
    )

    inicjacja = _wywolaj(
        "POST",
        f"{base_url}/auth/ksef-token",
        json={
            "challenge": challenge,
            "contextIdentifier": {"type": "Nip", "value": nip},
            "encryptedToken": encrypted_token,
            "publicKeyId": public_key_id,
        },
    ).json()

    reference_number = inicjacja["referenceNumber"]
    auth_token = inicjacja["authenticationToken"]["token"]
    naglowki = {"Authorization": f"Bearer {auth_token}"}

    uplynelo_s = 0.0
    status_info = None
    while uplynelo_s < LIMIT_OCZEKIWANIA_S:
        status_odp = _wywolaj(
            "GET", f"{base_url}/auth/{reference_number}", headers=naglowki
        ).json()
        status_info = status_odp["status"]
        if status_info["code"] != 100:
            break
        time.sleep(ODSTEP_ODPYTYWANIA_S)
        uplynelo_s += ODSTEP_ODPYTYWANIA_S
    else:
        raise KsefBlad(
            "Przekroczono czas oczekiwania na potwierdzenie uwierzytelnienia przez KSeF."
        )

    if status_info["code"] != 200:
        szczegoly = "; ".join(status_info.get("details") or [])
        opis = status_info.get("description", "Uwierzytelnianie nieudane.")
        raise KsefBlad(opis + (f" ({szczegoly})" if szczegoly else ""))

    return auth_token


def _uzyskaj_access_token(base_url: str, token: str, nip: str) -> str:
    """Uwierzytelnia sie tokenem KSeF i od razu wymienia wynik na accessToken
    (/auth/token/redeem). accessToken zyje tylko na czas tego wywolania -
    Faza 12B nie zarzadza sesjami dlugozyciowymi, kazda wysylka/test uzyskuje
    swiezy token."""
    auth_token = _uwierzytelnij_tokenem(base_url, token, nip)
    odpowiedz = _wywolaj(
        "POST",
        f"{base_url}/auth/token/redeem",
        headers={"Authorization": f"Bearer {auth_token}"},
    ).json()
    return odpowiedz["accessToken"]["token"]


def testuj_polaczenie(db: Session) -> dict:
    """Pelny cykl uwierzytelnienia tokenem KSeF - Faza 12A. Ma jedynie
    POTWIERDZIC, ze zapisany token dziala - accessToken/refreshToken NIE sa
    nigdzie zapisywane (wysylka faktur, Faza 12B, uzyskuje wlasny, swiezy
    token przy kazdej wysylce - patrz wyslij_fakture_do_ksef)."""
    firma = firma_service.pobierz_firme(db)  # zglasza czytelny HTTPException, jesli brak danych firmy

    token, srodowisko = pobierz_dane_polaczenia_ksef()
    if not token:
        raise HTTPException(
            status_code=400,
            detail="Brak zapisanego tokena KSeF - wprowadź go w Ustawieniach.",
        )

    base_url = _adres_bazowy(srodowisko)

    try:
        _uzyskaj_access_token(base_url, token, firma.nip)
    except KsefBlad as e:
        return {"powodzenie": False, "komunikat": e.komunikat, "srodowisko": srodowisko}
    except (KeyError, TypeError) as e:
        return {
            "powodzenie": False,
            "komunikat": f"Nieoczekiwana odpowiedź KSeF (brak pola {e}).",
            "srodowisko": srodowisko,
        }

    return {
        "powodzenie": True,
        "komunikat": "Połączono poprawnie - token KSeF jest aktywny.",
        "srodowisko": srodowisko,
    }


# -- Faza 12B: wysylka faktury (sesja interaktywna) --------------------------

STATUSY_FAKTURY_NIEWYSYLALNE = frozenset({StatusFaktury.ROBOCZA, StatusFaktury.ANULOWANA})

# Faktury, ktorych wysylka/sprawdzenie statusu TRWA w tym procesie. O tym, czy
# wolno zaczac wysylke, decyduje baza (status_ksef pod blokada wiersza) - ten
# zbior chroni tylko przed "Sprawdz status" uruchomionym w trakcie zywej
# wysylki, ktore mogloby uznac jeszcze niewyslany dokument za niedostarczony.
# Appka dziala jako jeden proces (gui/blokada_instancji.py).
_W_TRAKCIE: set[int] = set()
_BLOKADA_W_TRAKCIE = threading.Lock()
# Faktury czekajace na swoja kolej w wysylce zbiorczej - w bazie maja jeszcze
# stary status, a GUI nie moze w tym czasie proponowac ich wyslania.
_W_KOLEJCE: Counter[int] = Counter()


def czy_w_trakcie(faktura_id: int) -> bool:
    """Czy ten proces wlasnie wysyla/sprawdza fakture albo ma ja w kolejce."""
    with _BLOKADA_W_TRAKCIE:
        return faktura_id in _W_TRAKCIE or _W_KOLEJCE[faktura_id] > 0


@contextmanager
def _w_kolejce(faktura_ids: list[int]):
    oczekujace = set(faktura_ids)

    def zdejmij(faktura_id: int) -> None:
        with _BLOKADA_W_TRAKCIE:
            if faktura_id in oczekujace:
                oczekujace.remove(faktura_id)
                _W_KOLEJCE[faktura_id] -= 1

    with _BLOKADA_W_TRAKCIE:
        _W_KOLEJCE.update(oczekujace)
    try:
        yield zdejmij
    finally:
        for faktura_id in list(oczekujace):
            zdejmij(faktura_id)


@contextmanager
def _wylacznosc(faktura_id: int):
    with _BLOKADA_W_TRAKCIE:
        if faktura_id in _W_TRAKCIE:
            raise HTTPException(
                status_code=409,
                detail="Ta faktura jest właśnie wysyłana lub sprawdzana - poczekaj na wynik.",
            )
        _W_TRAKCIE.add(faktura_id)
    try:
        yield
    finally:
        with _BLOKADA_W_TRAKCIE:
            _W_TRAKCIE.discard(faktura_id)


def _pobierz_fakture_z_relacjami(db: Session, faktura_id: int) -> Faktura:
    zapytanie = (
        select(Faktura)
        .options(
            selectinload(Faktura.pozycje),
            selectinload(Faktura.klient).selectinload(Klient.firma),
            selectinload(Faktura.dokument_powiazany),
        )
        .where(Faktura.id == faktura_id)
    )
    faktura = db.execute(zapytanie).scalar_one_or_none()
    if faktura is None:
        raise HTTPException(status_code=404, detail="Nie znaleziono faktury o podanym id.")
    return faktura


def _sprawdz_czy_wysylalna(faktura: Faktura) -> None:
    if faktura.status in STATUSY_FAKTURY_NIEWYSYLALNE:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Nie można wysłać do KSeF faktury w statusie '{faktura.status.value}'."
            ),
        )
    if faktura.status_ksef == StatusKsef.PRZYJETA:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Faktura została już przyjęta przez KSeF (numer {faktura.numer_ksef})."
            ),
        )
    if faktura.status_ksef == StatusKsef.WYSYLANIE_W_TOKU:
        raise HTTPException(
            status_code=409,
            detail=(
                "Wysyłka tej faktury do KSeF nie została jeszcze rozstrzygnięta. "
                "Użyj „Sprawdź status KSeF” zamiast wysyłać ponownie."
            ),
        )


def _zaszyfruj_aes256_cbc(dane: bytes, klucz: bytes, iv: bytes) -> bytes:
    """AES-256-CBC z dopelnieniem PKCS#7, zgodnie z dokumentacja MF
    (sesja-interaktywna.md) - uzywane do szyfrowania tresci faktury XML."""
    dopelniacz = sym_padding.PKCS7(algorithms.AES.block_size).padder()
    dane_dopelnione = dopelniacz.update(dane) + dopelniacz.finalize()
    szyfr = Cipher(algorithms.AES(klucz), modes.CBC(iv)).encryptor()
    return szyfr.update(dane_dopelnione) + szyfr.finalize()


def _pobierz_upo(base_url: str, naglowki: dict, session_ref: str, invoice_ref: str) -> str:
    odpowiedz = _wywolaj(
        "GET",
        f"{base_url}/sessions/{session_ref}/invoices/{invoice_ref}/upo",
        headers=naglowki,
    )
    return odpowiedz.text


def _pobierz_xml_przyjetej(
    base_url: str, naglowki: dict, faktura: Faktura, nip: str
) -> bytes:
    """XML przyjetej faktury prosto z KSeF (dla wysylek sprzed zapisywania go).
    Bierzemy surowe bajty - od nich zalezy skrot w kodzie QR."""
    xml = _wywolaj(
        "GET", f"{base_url}/invoices/ksef/{faktura.numer_ksef}", headers=naglowki
    ).content
    nip_xml, data_xml, numer_xml = dane_z_xml(xml)
    try:
        brutto_xml = Decimal(kwota_brutto_z_xml(xml))
    except (TypeError, InvalidOperation):
        brutto_xml = None
    if (
        nip_xml != nip
        or numer_xml != faktura.numer
        or data_xml != faktura.data_wystawienia
        or brutto_xml != Decimal(faktura.suma_brutto_grosze) / 100
    ):
        raise KsefBlad(
            "Dokument pobrany z KSeF ma inny NIP sprzedawcy, numer, datę lub kwotę niż "
            "ta faktura - nie został zapisany."
        )
    return xml


def _opisz_wyjatek(e: Exception) -> str:
    if isinstance(e, KsefBlad):
        return e.komunikat
    logger.error("Nieoczekiwany błąd komunikacji z KSeF", exc_info=e)
    if isinstance(e, (KeyError, TypeError, ValueError)):
        return f"Nieoczekiwana odpowiedź KSeF ({type(e).__name__}: {e})."
    return f"Nieoczekiwany błąd ({type(e).__name__})."


def _wynik(faktura: Faktura, powodzenie: bool, komunikat: str) -> dict:
    return {
        "powodzenie": powodzenie,
        "komunikat": komunikat,
        "status_ksef": faktura.status_ksef.value,
        "numer_ksef": faktura.numer_ksef,
    }


def _zapisz_status_faktury_z_ksef(
    db: Session,
    faktura: Faktura,
    status_odp: dict,
    base_url: str,
    naglowki: dict,
) -> dict:
    """Zapisuje ostateczny wynik (przyjeta/odrzucona) na podstawie odpowiedzi
    GET /sessions/{ref}/invoices/{ref}. Numer KSeF trafia do bazy OD RAZU, przed
    pobieraniem UPO - brak UPO nie moze cofnac ani zgubic przyjecia."""
    status_info = status_odp["status"]
    kod = status_info["code"]

    if kod in KOD_STATUSU_FAKTURY_W_TOKU:
        return _wynik(faktura, False, "KSeF nadal przetwarza fakturę - sprawdź status za chwilę.")

    if kod == KOD_STATUSU_FAKTURY_SUKCES:
        numer_ksef = status_odp.get("ksefNumber")
        if not numer_ksef:
            raise KsefBlad("KSeF potwierdził przyjęcie faktury, ale nie podał numeru KSeF.")

        faktura.status_ksef = StatusKsef.PRZYJETA
        faktura.numer_ksef = numer_ksef
        faktura.przyczyna_odrzucenia_ksef = None
        db.commit()

        komunikat = f"Faktura przyjęta przez KSeF (numer {numer_ksef})."
        try:
            faktura.upo_xml = _pobierz_upo(
                base_url,
                naglowki,
                faktura.ksef_numer_ref_sesji,
                faktura.ksef_numer_ref_faktury,
            )
            db.commit()
        except Exception as e:
            db.rollback()
            komunikat += (
                f" Nie udało się jeszcze pobrać UPO: {_opisz_wyjatek(e)} "
                "Użyj „Sprawdź status KSeF”, żeby spróbować ponownie."
            )
        return _wynik(faktura, True, komunikat)

    szczegoly = "; ".join(status_info.get("details") or [])
    opis = status_info.get("description", "Faktura odrzucona przez KSeF.")
    komunikat = opis + (f" ({szczegoly})" if szczegoly else "")
    if kod == KOD_STATUSU_FAKTURY_DUPLIKAT:
        oryginal = (status_info.get("extensions") or {}).get("originalKsefNumber")
        if oryginal:
            # Numer zostaje na fakturze także po kolejnych próbach wysyłki -
            # na nim opiera się blokada anulowania (services/faktury.py).
            faktura.numer_ksef = oryginal
            komunikat += (
                f" KSeF wskazuje, że taki dokument już istnieje pod numerem {oryginal} - "
                "anulowanie jest zablokowane, sprawdź ten dokument w KSeF."
            )
        else:
            komunikat += (
                " KSeF zgłasza duplikat, ale nie podał numeru oryginału - sprawdź "
                "w KSeF, zanim anulujesz tę fakturę."
            )

    faktura.status_ksef = StatusKsef.ODRZUCONA
    faktura.przyczyna_odrzucenia_ksef = komunikat
    db.commit()
    return _wynik(faktura, False, komunikat)


def wyslij_fakture_do_ksef(
    db: Session,
    faktura_id: int,
    *,
    access_token: str | None = None,
    base_url: str | None = None,
) -> dict:
    """Wysyla pojedyncza fakture do KSeF sesja interaktywna: buduje i waliduje
    FA(3) (ksef_fa3_builder), otwiera sesje, szyfruje i wysyla dokument,
    zamyka sesje, odpytuje status pojedynczej faktury i - jesli przyjeta -
    pobiera UPO. Wynik (numer KSeF / UPO / przyczyna odrzucenia) jest
    zapisywany na rekordzie Faktura niezaleznie od wyniku.

    Wysylke wolno zaczac tylko ze statusu nie_wyslana/odrzucona; przejecie
    faktury (status wysylanie_w_toku) odbywa sie pod blokada wiersza. Jesli
    dokument mogl dotrzec do KSeF, a wyniku nie znamy, status zostaje
    wysylanie_w_toku - rozstrzyga go `sprawdz_status_w_ksef`.

    `access_token`/`base_url` - jesli podane (wysylka zbiorcza, patrz
    wyslij_faktury_zbiorczo), pomija wlasne uwierzytelnienie i uzywa
    JUZ uzyskanego accessToken - zeby wysylka wielu faktur naraz nie
    uwierzytelniala sie od nowa dla kazdej z osobna."""
    faktura = _pobierz_fakture_z_relacjami(db, faktura_id)
    _sprawdz_czy_wysylalna(faktura)

    try:
        xml_bytes = zbuduj_fa3_xml(faktura)
        waliduj_fa3_xml(xml_bytes)
    except KsefKwalifikowalnoscError as e:
        return {"powodzenie": False, "komunikat": str(e), "status_ksef": faktura.status_ksef.value}
    except Fa3WalidacjaError as e:
        komunikat = "Dokument nie przeszedł walidacji względem schematu FA(3): " + "; ".join(e.bledy)
        return {"powodzenie": False, "komunikat": komunikat, "status_ksef": faktura.status_ksef.value}

    token = firma = None
    if access_token is None:
        token, srodowisko = pobierz_dane_polaczenia_ksef()
        if not token:
            raise HTTPException(
                status_code=400,
                detail="Brak zapisanego tokena KSeF - wprowadź go w Ustawieniach.",
            )
        firma = firma_service.pobierz_firme(db)
        base_url = _adres_bazowy(srodowisko)

    with _wylacznosc(faktura_id):
        # Ponowny odczyt pod blokada wiersza (SELECT ... FOR UPDATE): rownolegle
        # zadanie lub anulowanie czeka na commit i widzi juz nowy stan.
        db.refresh(faktura, with_for_update=True)
        try:
            _sprawdz_czy_wysylalna(faktura)
        except HTTPException:
            db.rollback()
            raise
        faktura.status_ksef = StatusKsef.WYSYLANIE_W_TOKU
        faktura.ksef_numer_ref_sesji = None
        faktura.ksef_numer_ref_faktury = None
        faktura.ksef_xml = None
        faktura.ksef_srodowisko = _srodowisko_adresu(base_url)
        faktura.przyczyna_odrzucenia_ksef = None
        db.commit()

        mogla_dotrzec = False
        try:
            if access_token is None:
                access_token = _uzyskaj_access_token(base_url, token, firma.nip)
            naglowki = {"Authorization": f"Bearer {access_token}"}

            klucz_symetryczny = os.urandom(32)
            iv = os.urandom(16)
            cert_sym_b64, sym_key_id = _pobierz_klucz_szyfrowania(base_url, "SymmetricKeyEncryption")
            encrypted_symmetric_key = _szyfruj_rsa_oaep_sha256(klucz_symetryczny, cert_sym_b64)

            sesja = _wywolaj(
                "POST",
                f"{base_url}/sessions/online",
                headers=naglowki,
                json={
                    "formCode": {"systemCode": "FA (3)", "schemaVersion": "1-0E", "value": "FA"},
                    "encryption": {
                        "encryptedSymmetricKey": encrypted_symmetric_key,
                        "initializationVector": base64.b64encode(iv).decode("ascii"),
                        "publicKeyId": sym_key_id,
                    },
                },
            ).json()
            session_ref = sesja["referenceNumber"]
            # Zapis PRZED wyslaniem dokumentu: nawet po zamknieciu appki w
            # trakcie wysylki da sie zapytac KSeF, co trafilo do tej sesji.
            faktura.ksef_numer_ref_sesji = session_ref
            # Te same bajty, ktore zaraz poleca do KSeF - bez nich nie ma kodu QR.
            faktura.ksef_xml = xml_bytes
            db.commit()

            zaszyfrowana_faktura = _zaszyfruj_aes256_cbc(xml_bytes, klucz_symetryczny, iv)
            tresc = {
                "invoiceHash": sha256_base64(xml_bytes),
                "invoiceSize": len(xml_bytes),
                "encryptedInvoiceHash": sha256_base64(zaszyfrowana_faktura),
                "encryptedInvoiceSize": len(zaszyfrowana_faktura),
                "encryptedInvoiceContent": base64.b64encode(zaszyfrowana_faktura).decode("ascii"),
            }

            mogla_dotrzec = True
            try:
                wyslanie = _wywolaj(
                    "POST",
                    f"{base_url}/sessions/online/{session_ref}/invoices",
                    headers=naglowki,
                    json=tresc,
                ).json()
            except KsefBlad as e:
                if e.jednoznaczna_odmowa:
                    mogla_dotrzec = False
                raise
            invoice_ref = wyslanie["referenceNumber"]
            faktura.ksef_numer_ref_faktury = invoice_ref
            db.commit()

            try:
                _wywolaj("POST", f"{base_url}/sessions/online/{session_ref}/close", headers=naglowki)
            except KsefBlad as e:
                # Dokument jest juz w KSeF - mimo bledu zamkniecia pytamy o wynik.
                logger.warning("Nie udało się zamknąć sesji KSeF: %s", e.komunikat)

            uplynelo_s = 0.0
            while uplynelo_s < LIMIT_OCZEKIWANIA_FAKTURY_S:
                status_odp = _wywolaj(
                    "GET",
                    f"{base_url}/sessions/{session_ref}/invoices/{invoice_ref}",
                    headers=naglowki,
                ).json()
                if status_odp["status"]["code"] not in KOD_STATUSU_FAKTURY_W_TOKU:
                    break
                time.sleep(ODSTEP_ODPYTYWANIA_S)
                uplynelo_s += ODSTEP_ODPYTYWANIA_S
            else:
                raise KsefBlad(
                    "Faktura została wysłana do KSeF, ale przekroczono czas oczekiwania na "
                    "wynik przetwarzania."
                )

            return _zapisz_status_faktury_z_ksef(db, faktura, status_odp, base_url, naglowki)

        except Exception as e:
            db.rollback()
            komunikat = _opisz_wyjatek(e)
            if mogla_dotrzec:
                # Nie znamy wyniku - status zostaje WYSYLANIE_W_TOKU, zeby nie
                # zasugerowac czegos, czego nie wiemy na pewno.
                return _wynik(
                    faktura,
                    False,
                    f"{komunikat} Faktura mogła już dotrzeć do KSeF - nie wysyłaj jej "
                    "ponownie, użyj „Sprawdź status KSeF”.",
                )
            faktura.status_ksef = StatusKsef.NIE_WYSLANA
            db.commit()
            return _wynik(faktura, False, komunikat)


def sprawdz_status_w_ksef(db: Session, faktura_id: int) -> dict:
    """Rozstrzyga przerwana wysylke (status wysylanie_w_toku) albo dociaga
    brakujace UPO i XML (do kodu QR) przyjetej faktury. NIGDY nie wysyla dokumentu. Pyta tylko to
    srodowisko KSeF, do ktorego szla wysylka - gdy w Ustawieniach wybrane jest
    inne, odmawia bez laczenia sie (zapisany token nalezy do wybranego). Dla
    wysylek sprzed zapisywania srodowiska pyta o wybrane i zapamietuje je, gdy
    KSeF odpowie na temat tej faktury."""
    faktura = _pobierz_fakture_z_relacjami(db, faktura_id)

    with _wylacznosc(faktura_id):
        db.refresh(faktura)
        w_toku = faktura.status_ksef == StatusKsef.WYSYLANIE_W_TOKU
        przyjeta = faktura.status_ksef == StatusKsef.PRZYJETA
        brak_upo = przyjeta and not faktura.upo_xml
        brak_xml = przyjeta and faktura.ksef_xml is None and bool(faktura.numer_ksef)
        if not (w_toku or brak_upo or brak_xml):
            raise HTTPException(
                status_code=400,
                detail="Ta faktura nie ma nierozstrzygniętej wysyłki ani brakującego UPO.",
            )

        session_ref = faktura.ksef_numer_ref_sesji
        invoice_ref = faktura.ksef_numer_ref_faktury
        if w_toku and not session_ref:
            # Wersje do 1.3.0 zapisywaly numer sesji dopiero PO wyslaniu
            # dokumentu i nie zapisywaly srodowiska. Dla takiego rekordu wynik
            # jest nieznany - status zostaje, zeby nie wyslac faktury drugi raz.
            if not faktura.ksef_srodowisko:
                return _wynik(
                    faktura,
                    False,
                    "Tej wysyłki nie da się sprawdzić automatycznie: pochodzi ze starszej "
                    "wersji programu i nie ma numeru sesji KSeF. Sprawdź w KSeF, czy faktura "
                    "tam jest, i nie wystawiaj jej drugi raz. Ponowna wysyłka i anulowanie "
                    "pozostają zablokowane.",
                )
            # Obecna wersja zapisuje numer sesji przed wyslaniem dokumentu, wiec
            # jego brak oznacza, ze wysylka nie doszla do tego etapu.
            faktura.status_ksef = StatusKsef.NIE_WYSLANA
            db.commit()
            return _wynik(
                faktura,
                False,
                "Wysyłka została przerwana przed przekazaniem dokumentu do KSeF - można "
                "wysłać ponownie.",
            )
        if brak_upo and not brak_xml and not (session_ref and invoice_ref):
            raise HTTPException(
                status_code=400,
                detail="Brak numerów referencyjnych - UPO trzeba pobrać bezpośrednio z KSeF.",
            )

        token, srodowisko = pobierz_dane_polaczenia_ksef()
        if faktura.ksef_srodowisko and faktura.ksef_srodowisko != srodowisko:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Ta faktura została wysłana do środowiska {faktura.ksef_srodowisko}, "
                    f"a w Ustawieniach wybrane jest {srodowisko}. Przełącz środowisko "
                    "i wpisz jego token, a potem sprawdź status ponownie."
                ),
            )
        if not token:
            raise HTTPException(
                status_code=400,
                detail="Brak zapisanego tokena KSeF - wprowadź go w Ustawieniach.",
            )
        firma = firma_service.pobierz_firme(db)
        base_url = _adres_bazowy(srodowisko)

        try:
            access_token = _uzyskaj_access_token(base_url, token, firma.nip)
            naglowki = {"Authorization": f"Bearer {access_token}"}

            if przyjeta:
                pobrane, bledy = [], []
                # Osobno: blad jednego pobrania nie moze zgubic drugiego.
                if brak_upo and session_ref and invoice_ref:
                    try:
                        faktura.upo_xml = _pobierz_upo(
                            base_url, naglowki, session_ref, invoice_ref
                        )
                        faktura.ksef_srodowisko = srodowisko
                        db.commit()
                        pobrane.append("UPO")
                    except Exception as e:
                        db.rollback()
                        bledy.append(f"UPO: {_opisz_wyjatek(e)}")
                if brak_xml:
                    try:
                        faktura.ksef_xml = _pobierz_xml_przyjetej(
                            base_url, naglowki, faktura, firma.nip
                        )
                        faktura.ksef_srodowisko = srodowisko
                        db.commit()
                        pobrane.append("dane do kodu QR")
                    except Exception as e:
                        db.rollback()
                        bledy.append(f"dane do kodu QR: {_opisz_wyjatek(e)}")
                komunikat = f"Pobrano {' i '.join(pobrane)}." if pobrane else ""
                if bledy:
                    komunikat += (
                        f" Nie udało się pobrać (środowisko {srodowisko}) - "
                        + "; ".join(bledy)
                    )
                return _wynik(faktura, not bledy, komunikat.strip())

            if not invoice_ref:
                # Odpowiedz na wyslanie dokumentu nie dotarla - kazda sesja
                # appki zawiera najwyzej jedna fakture.
                lista = _wywolaj(
                    "GET", f"{base_url}/sessions/{session_ref}/invoices", headers=naglowki
                ).json()["invoices"]
                if not lista:
                    try:
                        _wywolaj(
                            "POST",
                            f"{base_url}/sessions/online/{session_ref}/close",
                            headers=naglowki,
                        )
                    except KsefBlad as e:
                        logger.warning("Nie udało się zamknąć sesji KSeF: %s", e.komunikat)
                    sesja = _wywolaj(
                        "GET", f"{base_url}/sessions/{session_ref}", headers=naglowki
                    ).json()
                    # 440 = "Sesja anulowana - nie przeslano faktur": jedyny stan,
                    # w ktorym KSeF potwierdza, ze dokument nie dotarl.
                    if sesja["status"]["code"] != KOD_STATUSU_SESJI_BEZ_FAKTUR:
                        return _wynik(
                            faktura,
                            False,
                            "KSeF nie potwierdził jeszcze, czy faktura dotarła - "
                            "sprawdź status za kilka minut.",
                        )
                    faktura.status_ksef = StatusKsef.NIE_WYSLANA
                    faktura.ksef_numer_ref_sesji = None
                    db.commit()
                    return _wynik(
                        faktura, False, "KSeF nie otrzymał faktury - można wysłać ją ponownie."
                    )
                invoice_ref = lista[0]["referenceNumber"]
                faktura.ksef_numer_ref_faktury = invoice_ref
                db.commit()

            status_odp = _wywolaj(
                "GET",
                f"{base_url}/sessions/{session_ref}/invoices/{invoice_ref}",
                headers=naglowki,
            ).json()
            faktura.ksef_srodowisko = srodowisko
            db.commit()
            return _zapisz_status_faktury_z_ksef(db, faktura, status_odp, base_url, naglowki)

        except Exception as e:
            db.rollback()
            return _wynik(
                faktura,
                False,
                f"Nie udało się sprawdzić statusu (środowisko {srodowisko}): {_opisz_wyjatek(e)}",
            )


def wyslij_faktury_zbiorczo(db: Session, faktura_ids: list[int]) -> list[dict]:
    """Wysyla wiele faktur w jednym wywolaniu (Faza 12D) - uwierzytelnia sie
    RAZ (jeden accessToken wspoldzielony miedzy wszystkimi fakturami), zamiast
    wywolywac wyslij_fakture_do_ksef() osobno dla kazdej, co przy wiekszej
    liczbie faktur oznaczaloby tyle samo pelnych cykli uwierzytelnienia."""
    faktura_ids = list(dict.fromkeys(faktura_ids))
    with _w_kolejce(faktura_ids) as zdejmij:
        firma = firma_service.pobierz_firme(db)
        token, srodowisko = pobierz_dane_polaczenia_ksef()
        if not token:
            raise HTTPException(
                status_code=400,
                detail="Brak zapisanego tokena KSeF - wprowadź go w Ustawieniach.",
            )
        base_url = _adres_bazowy(srodowisko)

        try:
            access_token = _uzyskaj_access_token(base_url, token, firma.nip)
        except Exception as e:
            # Nie wiadomo, ktorej konkretnie faktury dotyczy blad uwierzytelnienia -
            # ten sam komunikat dla kazdej z zadanych pozycji, status bez zmian.
            komunikat = _opisz_wyjatek(e)
            return [
                {
                    "faktura_id": faktura_id,
                    "powodzenie": False,
                    "komunikat": komunikat,
                    "status_ksef": None,
                    "numer_ksef": None,
                }
                for faktura_id in faktura_ids
            ]

        wyniki = []
        for faktura_id in faktura_ids:
            try:
                wynik = wyslij_fakture_do_ksef(
                    db, faktura_id, access_token=access_token, base_url=base_url
                )
            except HTTPException as e:
                wynik = {"powodzenie": False, "komunikat": str(e.detail), "status_ksef": None}
            except Exception as e:
                db.rollback()
                wynik = {"powodzenie": False, "komunikat": _opisz_wyjatek(e), "status_ksef": None}
            zdejmij(faktura_id)
            wynik["faktura_id"] = faktura_id
            wyniki.append(wynik)
        return wyniki
