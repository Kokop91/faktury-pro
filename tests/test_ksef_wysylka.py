"""Testy regresji wysylki do KSeF. KSeF jest w calosci atrapa (podmienione
`requests.request` w ksef_service) - nieznany adres konczy test bledem, wiec
zadne zadanie nie moze wyjsc do sieci."""

import base64
import logging
import threading
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone

import pytest
import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi import HTTPException
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Faktura, Firma, StatusFaktury, StatusKsef
from app.services import faktury as faktury_service
from app.services import ksef_service
from gui import api_client
from tests.conftest import TEST_DATABASE_URL, migruj_baze
from tests.factories import build_faktura

TOKEN = "SEKRETNY-TOKEN-TESTOWY"


def _certyfikat_b64() -> str:
    klucz = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nazwa = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "atrapa")])
    teraz = datetime.now(timezone.utc)
    certyfikat = (
        x509.CertificateBuilder()
        .subject_name(nazwa)
        .issuer_name(nazwa)
        .public_key(klucz.public_key())
        .serial_number(1)
        .not_valid_before(teraz)
        .not_valid_after(teraz + timedelta(days=1))
        .sign(klucz, hashes.SHA256())
    )
    return base64.b64encode(certyfikat.public_bytes(serialization.Encoding.DER)).decode("ascii")


CERTYFIKAT = _certyfikat_b64()


class Odpowiedz:
    def __init__(self, dane=None, status_code=200, tekst=""):
        self.status_code = status_code
        self._dane = dane
        self.text = tekst

    def json(self):
        if self._dane is None:
            raise ValueError("brak JSON")
        return self._dane


class AtrapaKsef:
    """Scenariusz ustawia sie przez `nadpisz[nazwa] = funkcja_lub_Odpowiedz`."""

    def __init__(self):
        self.wywolania: list[tuple[str, str]] = []
        self.adresy: list[str] = []
        self.nadpisz = {}
        self._blokada = threading.Lock()

    def ile(self, nazwa):
        return sum(1 for n, _ in self.wywolania if n == nazwa)

    def __call__(self, metoda, url, **kwargs):
        sciezka = url.split("/v2", 1)[1]
        czesci = sciezka.strip("/").split("/")
        nazwa, domyslna = self._rozpoznaj(metoda, sciezka, czesci)
        with self._blokada:
            self.wywolania.append((nazwa, sciezka))
            self.adresy.append(url)
        odpowiedz = self.nadpisz.get(nazwa, domyslna)
        if callable(odpowiedz):
            odpowiedz = odpowiedz()
        if isinstance(odpowiedz, Exception):
            raise odpowiedz
        return odpowiedz

    def _rozpoznaj(self, metoda, sciezka, czesci):
        n = self.ile("otwarcie") + 1
        stale = {
            ("GET", "/security/public-key-certificates"): (
                "certyfikaty",
                [
                    {
                        "usage": ["KsefTokenEncryption", "SymmetricKeyEncryption"],
                        "certificate": CERTYFIKAT,
                        "publicKeyId": "klucz",
                    }
                ],
            ),
            ("POST", "/auth/challenge"): ("challenge", {"challenge": "c", "timestampMs": 1}),
            ("POST", "/auth/ksef-token"): (
                "logowanie",
                {"referenceNumber": "AUTH", "authenticationToken": {"token": "a"}},
            ),
            ("GET", "/auth/AUTH"): ("status_logowania", {"status": {"code": 200}}),
            ("POST", "/auth/token/redeem"): ("redeem", {"accessToken": {"token": "b"}}),
            ("POST", "/sessions/online"): ("otwarcie", {"referenceNumber": f"SESJA-{n}"}),
        }
        if (metoda, sciezka) in stale:
            nazwa, dane = stale[(metoda, sciezka)]
            return nazwa, Odpowiedz(dane)
        if metoda == "POST" and czesci[-1] == "invoices":
            return "wyslanie", Odpowiedz({"referenceNumber": f"DOK-{czesci[2]}"}, 202)
        if metoda == "POST" and czesci[-1] == "close":
            return "zamkniecie", Odpowiedz(status_code=204)
        if metoda == "GET" and czesci[-1] == "upo":
            return "upo", Odpowiedz(tekst="<UPO/>")
        if metoda == "GET" and czesci[0] == "sessions" and len(czesci) == 4:
            return "status", przyjeta(czesci[1])
        if metoda == "GET" and czesci[-1] == "invoices":
            return "lista", Odpowiedz({"invoices": []})
        if metoda == "GET" and czesci[0] == "sessions" and len(czesci) == 2:
            return "sesja", Odpowiedz({"status": {"code": 100}})
        raise AssertionError(f"Nieoczekiwane wywołanie KSeF: {metoda} {sciezka}")


def przyjeta(znacznik="X"):
    return Odpowiedz({"status": {"code": 200}, "ksefNumber": f"KSEF-{znacznik}"})


def odrzucona():
    return Odpowiedz({"status": {"code": 450, "description": "Błąd semantyki"}})


def zerwane():
    return requests.exceptions.ConnectionError("zerwane połączenie")


def blad_http(kod):
    return Odpowiedz({}, kod)


@pytest.fixture
def atrapa(monkeypatch):
    ksef = AtrapaKsef()
    monkeypatch.setattr(ksef_service.requests, "request", ksef)
    monkeypatch.setattr(ksef_service, "pobierz_dane_polaczenia_ksef", lambda: (TOKEN, "testowe"))
    monkeypatch.setattr(ksef_service.time, "sleep", lambda s: None)
    return ksef


def _wystawiona(db) -> int:
    faktura = build_faktura(db)
    faktury_service.zmien_status_faktury(db, faktura.id, StatusFaktury.WYSTAWIONA)
    return faktura.id


@pytest.fixture
def faktura_id(db_session, seed_firma):
    return _wystawiona(db_session)


def _wyslij(db, faktura_id):
    return ksef_service.wyslij_fakture_do_ksef(db, faktura_id)


def _sprawdz(db, faktura_id):
    return ksef_service.sprawdz_status_w_ksef(db, faktura_id)


def _rekord(db, faktura_id) -> Faktura:
    db.expire_all()
    return db.get(Faktura, faktura_id)


def _oczekuj_odmowy(funkcja, kod):
    with pytest.raises(HTTPException) as blad:
        funkcja()
    assert blad.value.status_code == kod


def test_sukces_i_brak_ponownej_wysylki(db_session, atrapa, faktura_id):
    wynik = _wyslij(db_session, faktura_id)

    faktura = _rekord(db_session, faktura_id)
    assert wynik["powodzenie"] is True
    assert faktura.status_ksef == StatusKsef.PRZYJETA
    assert faktura.numer_ksef == "KSEF-SESJA-1"
    assert faktura.upo_xml == "<UPO/>"
    przed = len(atrapa.wywolania)
    _oczekuj_odmowy(lambda: _wyslij(db_session, faktura_id), 400)
    assert len(atrapa.wywolania) == przed
    assert atrapa.ile("wyslanie") == 1


def test_po_odrzuceniu_mozna_wyslac_ponownie(db_session, atrapa, faktura_id):
    atrapa.nadpisz["status"] = odrzucona
    assert _wyslij(db_session, faktura_id)["status_ksef"] == "odrzucona"

    del atrapa.nadpisz["status"]
    wynik = _wyslij(db_session, faktura_id)

    faktura = _rekord(db_session, faktura_id)
    assert wynik["powodzenie"] is True
    assert faktura.przyczyna_odrzucenia_ksef is None
    assert faktura.ksef_numer_ref_sesji == "SESJA-2"


def test_stary_numer_referencyjny_nie_blokuje_po_bledzie_logowania(db_session, atrapa, faktura_id):
    atrapa.nadpisz["status"] = odrzucona
    _wyslij(db_session, faktura_id)
    atrapa.nadpisz["challenge"] = blad_http(500)

    wynik = _wyslij(db_session, faktura_id)

    faktura = _rekord(db_session, faktura_id)
    assert wynik["status_ksef"] == "nie_wyslana"
    assert faktura.ksef_numer_ref_sesji is None
    assert faktura.ksef_numer_ref_faktury is None


def test_numer_ksef_zostaje_mimo_bledu_upo(db_session, atrapa, faktura_id):
    atrapa.nadpisz["upo"] = zerwane

    wynik = _wyslij(db_session, faktura_id)

    faktura = _rekord(db_session, faktura_id)
    assert wynik["powodzenie"] is True
    assert "UPO" in wynik["komunikat"]
    assert faktura.status_ksef == StatusKsef.PRZYJETA
    assert faktura.numer_ksef == "KSEF-SESJA-1"
    assert faktura.upo_xml is None

    del atrapa.nadpisz["upo"]
    assert _sprawdz(db_session, faktura_id)["powodzenie"] is True
    assert _rekord(db_session, faktura_id).upo_xml == "<UPO/>"
    assert atrapa.ile("wyslanie") == 1


def test_przyjecie_bez_numeru_nie_jest_przyjeciem(db_session, atrapa, faktura_id):
    atrapa.nadpisz["status"] = Odpowiedz({"status": {"code": 200}})

    _wyslij(db_session, faktura_id)

    assert _rekord(db_session, faktura_id).status_ksef == StatusKsef.WYSYLANIE_W_TOKU


@pytest.mark.parametrize(
    "krok,odpowiedz",
    [
        ("otwarcie", zerwane),
        ("otwarcie", Odpowiedz({})),
        ("wyslanie", blad_http(400)),
    ],
)
def test_pewny_brak_dostarczenia_pozwala_ponowic(db_session, atrapa, faktura_id, krok, odpowiedz):
    atrapa.nadpisz[krok] = odpowiedz

    assert _wyslij(db_session, faktura_id)["status_ksef"] == "nie_wyslana"


@pytest.mark.parametrize(
    "odpowiedz",
    [zerwane, blad_http(500), blad_http(408), Odpowiedz(None, 202), Odpowiedz({})],
)
def test_nieznany_wynik_wysylki_blokuje_ponowienie(db_session, atrapa, faktura_id, odpowiedz):
    atrapa.nadpisz["wyslanie"] = odpowiedz

    wynik = _wyslij(db_session, faktura_id)

    assert wynik["status_ksef"] == "wysylanie_w_toku"
    _oczekuj_odmowy(lambda: _wyslij(db_session, faktura_id), 409)
    assert atrapa.ile("wyslanie") == 1
    assert _rekord(db_session, faktura_id).ksef_numer_ref_sesji == "SESJA-1"


def test_sprawdzenie_znajduje_dokument_po_zerwanym_wysylaniu(db_session, atrapa, faktura_id):
    atrapa.nadpisz["wyslanie"] = zerwane
    _wyslij(db_session, faktura_id)
    atrapa.nadpisz["lista"] = Odpowiedz({"invoices": [{"referenceNumber": "DOK-1"}]})

    wynik = _sprawdz(db_session, faktura_id)

    assert wynik["status_ksef"] == "przyjeta"
    assert _rekord(db_session, faktura_id).ksef_numer_ref_faktury == "DOK-1"
    assert atrapa.ile("wyslanie") == 1


@pytest.mark.parametrize(
    "kod_sesji,oczekiwany",
    [(440, "nie_wyslana"), (100, "wysylanie_w_toku"), (170, "wysylanie_w_toku")],
)
def test_pusta_sesja_zwalnia_tylko_po_potwierdzeniu(
    db_session, atrapa, faktura_id, kod_sesji, oczekiwany
):
    atrapa.nadpisz["wyslanie"] = zerwane
    _wyslij(db_session, faktura_id)
    atrapa.nadpisz["sesja"] = Odpowiedz({"status": {"code": kod_sesji}})

    assert _sprawdz(db_session, faktura_id)["status_ksef"] == oczekiwany


def test_blad_zamkniecia_sesji_nie_przerywa_sprawdzenia(db_session, atrapa, faktura_id):
    atrapa.nadpisz["zamkniecie"] = blad_http(500)

    assert _wyslij(db_session, faktura_id)["status_ksef"] == "przyjeta"


def test_przekroczony_czas_i_pozniejsze_sprawdzenie(db_session, atrapa, faktura_id):
    atrapa.nadpisz["status"] = Odpowiedz({"status": {"code": 150}})
    assert _wyslij(db_session, faktura_id)["status_ksef"] == "wysylanie_w_toku"
    assert _sprawdz(db_session, faktura_id)["status_ksef"] == "wysylanie_w_toku"

    atrapa.nadpisz["status"] = zerwane
    assert _sprawdz(db_session, faktura_id)["status_ksef"] == "wysylanie_w_toku"

    del atrapa.nadpisz["status"]
    assert _sprawdz(db_session, faktura_id)["status_ksef"] == "przyjeta"
    assert atrapa.ile("wyslanie") == 1


def _w_toku_bez_sesji(db, faktura_id, srodowisko):
    faktura = _rekord(db, faktura_id)
    faktura.status_ksef = StatusKsef.WYSYLANIE_W_TOKU
    faktura.ksef_srodowisko = srodowisko
    db.commit()


def test_stary_rekord_bez_numeru_sesji_nie_odblokowuje_wysylki(db_session, atrapa, faktura_id):
    """Wersja 1.3.0 mogla wyslac dokument przed zapisaniem numeru sesji."""
    _w_toku_bez_sesji(db_session, faktura_id, None)

    wynik = _sprawdz(db_session, faktura_id)

    assert wynik["status_ksef"] == "wysylanie_w_toku"
    assert "pozostają zablokowane" in wynik["komunikat"]
    _oczekuj_odmowy(lambda: _wyslij(db_session, faktura_id), 409)
    _oczekuj_odmowy(lambda: _anuluj(db_session, faktura_id), 400)
    assert atrapa.wywolania == []


def test_przerwana_przed_sesja_w_obecnej_wersji_pozwala_ponowic(db_session, atrapa, faktura_id):
    _w_toku_bez_sesji(db_session, faktura_id, "testowe")

    assert _sprawdz(db_session, faktura_id)["status_ksef"] == "nie_wyslana"
    assert atrapa.wywolania == []


def test_api_zglasza_operacje_w_trakcie(client, db_session, atrapa, faktura_id):
    """GUI po przekroczeniu czasu czyta fakture, gdy serwer jeszcze wysyla."""
    w_trakcie = []

    def status():
        w_trakcie.append(client.get(f"/faktury/{faktura_id}").json()["ksef_w_trakcie"])
        return przyjeta()

    atrapa.nadpisz["status"] = status
    _wyslij(db_session, faktura_id)

    assert w_trakcie == [True]
    assert client.get(f"/faktury/{faktura_id}").json()["ksef_w_trakcie"] is False


def test_zbiorcza_oznacza_cala_paczke_od_poczatku(db_session, atrapa, faktura_id):
    druga = _wystawiona(db_session)
    stany = []

    def stan():
        stany.append(tuple(map(ksef_service.czy_w_trakcie, (faktura_id, druga))))

    def logowanie():
        stan()
        return Odpowiedz({"accessToken": {"token": "b"}})

    def status():
        stan()
        return przyjeta()

    atrapa.nadpisz.update(redeem=logowanie, status=status)
    ksef_service.wyslij_faktury_zbiorczo(db_session, [faktura_id, druga])

    # logowanie, wysylka pierwszej (druga w kolejce), wysylka drugiej
    assert stany == [(True, True), (True, True), (False, True)]
    assert not ksef_service.czy_w_trakcie(faktura_id)
    assert not ksef_service.czy_w_trakcie(druga)


def _przerwij():
    raise KeyboardInterrupt


@pytest.mark.parametrize("przerwane", [False, True])
def test_zbiorcza_po_bledzie_nie_zostawia_kolejki(db_session, atrapa, faktura_id, przerwane):
    atrapa.nadpisz["redeem"] = _przerwij if przerwane else Odpowiedz({})

    with pytest.raises(KeyboardInterrupt) if przerwane else nullcontext():
        ksef_service.wyslij_faktury_zbiorczo(db_session, [faktura_id])

    assert not ksef_service.czy_w_trakcie(faktura_id)


def duplikat(numer="KSEF-ORYG"):
    rozszerzenia = {"originalKsefNumber": numer} if numer else None
    return lambda: Odpowiedz({"status": {"code": 440, "extensions": rozszerzenia}})


def _anuluj(db, faktura_id):
    return faktury_service.zmien_status_faktury(db, faktura_id, StatusFaktury.ANULOWANA)


def _oczekuj_blokady_duplikatu(client, db, faktura_id):
    with pytest.raises(HTTPException) as blad:
        _anuluj(db, faktura_id)
    assert blad.value.status_code == 400
    assert "KSEF-ORYG" in blad.value.detail

    odpowiedz = client.patch(f"/faktury/{faktura_id}/status", json={"status": "anulowana"})
    assert odpowiedz.status_code == 400
    assert "KSEF-ORYG" in odpowiedz.json()["detail"]

    faktura = _rekord(db, faktura_id)
    assert (faktura.status, faktura.numer_ksef) == (StatusFaktury.WYSTAWIONA, "KSEF-ORYG")


@pytest.mark.parametrize("droga", ["pojedyncza", "zbiorcza", "sprawdz_status"])
def test_duplikat_blokuje_anulowanie(client, db_session, atrapa, faktura_id, droga):
    atrapa.nadpisz["status"] = duplikat()
    if droga == "zbiorcza":
        wynik = ksef_service.wyslij_faktury_zbiorczo(db_session, [faktura_id])[0]
    elif droga == "sprawdz_status":
        atrapa.nadpisz["status"] = zerwane
        _wyslij(db_session, faktura_id)
        atrapa.nadpisz["status"] = duplikat()
        wynik = _sprawdz(db_session, faktura_id)
    else:
        wynik = _wyslij(db_session, faktura_id)

    assert wynik["status_ksef"] == "odrzucona"
    assert wynik["numer_ksef"] == "KSEF-ORYG"
    assert client.get(f"/faktury/{faktura_id}").json()["numer_ksef"] == "KSEF-ORYG"
    _oczekuj_blokady_duplikatu(client, db_session, faktura_id)


@pytest.mark.parametrize(
    "krok,odpowiedz,status_po",
    [
        ("challenge", blad_http(500), "nie_wyslana"),
        ("wyslanie", blad_http(400), "nie_wyslana"),
        ("status", odrzucona, "odrzucona"),
        ("status", duplikat(None), "odrzucona"),
        ("status", zerwane, "wysylanie_w_toku"),
    ],
)
def test_blokada_duplikatu_przetrwa_kolejna_probe(
    client, db_session, atrapa, faktura_id, krok, odpowiedz, status_po
):
    atrapa.nadpisz["status"] = duplikat()
    _wyslij(db_session, faktura_id)
    atrapa.nadpisz = {krok: odpowiedz}

    assert _wyslij(db_session, faktura_id)["status_ksef"] == status_po

    if status_po == "wysylanie_w_toku":
        _oczekuj_odmowy(lambda: _anuluj(db_session, faktura_id), 400)
    else:
        _oczekuj_blokady_duplikatu(client, db_session, faktura_id)


@pytest.mark.parametrize("odpowiedz", [odrzucona, duplikat(None)])
def test_odrzucenie_bez_numeru_oryginalu_pozwala_anulowac(
    db_session, atrapa, faktura_id, odpowiedz
):
    atrapa.nadpisz["status"] = odpowiedz

    _wyslij(db_session, faktura_id)

    assert _rekord(db_session, faktura_id).numer_ksef is None
    assert _anuluj(db_session, faktura_id).status == StatusFaktury.ANULOWANA


def test_token_nie_trafia_do_logow(db_session, atrapa, faktura_id, caplog):
    atrapa.nadpisz["logowanie"] = Odpowiedz({})

    with caplog.at_level(logging.DEBUG):
        wynik = _wyslij(db_session, faktura_id)

    assert TOKEN not in caplog.text
    assert TOKEN not in wynik["komunikat"]


def test_zbiorcza_usuwa_duplikaty_i_nie_przerywa_na_bledzie(db_session, atrapa, faktura_id):
    druga, trzecia = _wystawiona(db_session), _wystawiona(db_session)
    odpowiedzi = iter(
        [Odpowiedz({"referenceNumber": "D1"}), RuntimeError("boom"), Odpowiedz({"referenceNumber": "D3"})]
    )
    atrapa.nadpisz["wyslanie"] = lambda: next(odpowiedzi)

    wyniki = ksef_service.wyslij_faktury_zbiorczo(
        db_session, [faktura_id, faktura_id, druga, trzecia, 999_999]
    )

    assert [w["faktura_id"] for w in wyniki] == [faktura_id, druga, trzecia, 999_999]
    assert [w["powodzenie"] for w in wyniki] == [True, False, True, False]
    assert wyniki[1]["status_ksef"] == "wysylanie_w_toku"
    assert atrapa.ile("wyslanie") == 3
    assert atrapa.ile("logowanie") == 1


def test_zbiorcza_blad_logowania_nie_zmienia_statusow(db_session, atrapa, faktura_id):
    atrapa.nadpisz["redeem"] = Odpowiedz({})

    wyniki = ksef_service.wyslij_faktury_zbiorczo(db_session, [faktura_id])

    assert wyniki[0]["powodzenie"] is False
    assert _rekord(db_session, faktura_id).status_ksef == StatusKsef.NIE_WYSLANA


def test_sprawdzenie_w_trakcie_wysylki_jest_odrzucane(db_session, atrapa, faktura_id):
    def status_w_trakcie():
        _oczekuj_odmowy(lambda: _sprawdz(db_session, faktura_id), 409)
        return przyjeta()

    atrapa.nadpisz["status"] = status_w_trakcie

    assert _wyslij(db_session, faktura_id)["status_ksef"] == "przyjeta"


@pytest.mark.parametrize("status_ksef", [StatusKsef.PRZYJETA, StatusKsef.WYSYLANIE_W_TOKU])
def test_nie_mozna_anulowac_przyjetej_ani_w_toku(db_session, faktura_id, status_ksef):
    faktura = _rekord(db_session, faktura_id)
    faktura.status_ksef = status_ksef
    db_session.commit()

    _oczekuj_odmowy(
        lambda: faktury_service.zmien_status_faktury(
            db_session, faktura_id, StatusFaktury.ANULOWANA
        ),
        400,
    )

    assert _rekord(db_session, faktura_id).status == StatusFaktury.WYSTAWIONA


@pytest.mark.parametrize("status_ksef", [StatusKsef.NIE_WYSLANA, StatusKsef.ODRZUCONA])
def test_zwykle_anulowanie_dziala(db_session, atrapa, faktura_id, status_ksef):
    faktura = _rekord(db_session, faktura_id)
    faktura.status_ksef = status_ksef
    db_session.commit()

    faktury_service.zmien_status_faktury(db_session, faktura_id, StatusFaktury.ANULOWANA)

    _oczekuj_odmowy(lambda: _wyslij(db_session, faktura_id), 400)
    assert atrapa.wywolania == []


def test_endpoint_sprawdzenia_statusu(client, db_session, atrapa, faktura_id):
    adres = f"/faktury/{faktura_id}/ksef/sprawdz-status"
    assert client.post(adres).status_code == 400

    atrapa.nadpisz["status"] = Odpowiedz({"status": {"code": 150}})
    client.post(f"/faktury/{faktura_id}/ksef/wyslij")
    del atrapa.nadpisz["status"]
    odpowiedz = client.post(adres)

    assert odpowiedz.status_code == 200
    assert odpowiedz.json()["status_ksef"] == "przyjeta"


# -- Srodowisko KSeF zapisane przy fakturze. --


def _ustaw_srodowisko(monkeypatch, srodowisko):
    monkeypatch.setattr(ksef_service, "pobierz_dane_polaczenia_ksef", lambda: (TOKEN, srodowisko))


@pytest.mark.parametrize("srodowisko", ["testowe", "produkcyjne"])
@pytest.mark.parametrize("zbiorczo", [False, True])
def test_wysylka_zapisuje_srodowisko(
    monkeypatch, db_session, atrapa, faktura_id, srodowisko, zbiorczo
):
    _ustaw_srodowisko(monkeypatch, srodowisko)

    if zbiorczo:
        ksef_service.wyslij_faktury_zbiorczo(db_session, [faktura_id])
    else:
        _wyslij(db_session, faktura_id)

    assert _rekord(db_session, faktura_id).ksef_srodowisko == srodowisko


@pytest.mark.parametrize("pierwotne,inne", [("testowe", "produkcyjne"), ("produkcyjne", "testowe")])
@pytest.mark.parametrize("krok", ["status", "upo"])
def test_sprawdzenie_pyta_tylko_pierwotne_srodowisko(
    monkeypatch, db_session, atrapa, faktura_id, pierwotne, inne, krok
):
    _ustaw_srodowisko(monkeypatch, pierwotne)
    atrapa.nadpisz[krok] = zerwane
    _wyslij(db_session, faktura_id)
    del atrapa.nadpisz[krok]
    status_przed = _rekord(db_session, faktura_id).status_ksef
    przed = len(atrapa.adresy)

    _ustaw_srodowisko(monkeypatch, inne)
    _oczekuj_odmowy(lambda: _sprawdz(db_session, faktura_id), 400)

    faktura = _rekord(db_session, faktura_id)
    assert len(atrapa.adresy) == przed
    assert (faktura.status_ksef, faktura.ksef_srodowisko) == (status_przed, pierwotne)

    _ustaw_srodowisko(monkeypatch, pierwotne)
    assert _sprawdz(db_session, faktura_id)["powodzenie"] is True
    baza = ksef_service.ADRESY_BAZOWE[pierwotne] + "/"
    assert all(adres.startswith(baza) for adres in atrapa.adresy)


def test_ponowna_wysylka_po_odrzuceniu_zapisuje_nowe_srodowisko(
    monkeypatch, db_session, atrapa, faktura_id
):
    atrapa.nadpisz["status"] = odrzucona
    _wyslij(db_session, faktura_id)
    del atrapa.nadpisz["status"]
    _ustaw_srodowisko(monkeypatch, "produkcyjne")

    _wyslij(db_session, faktura_id)

    assert _rekord(db_session, faktura_id).ksef_srodowisko == "produkcyjne"


@pytest.mark.parametrize("odpowiedz,zapisane", [(None, "testowe"), (zerwane, None)])
def test_stara_wysylka_bez_srodowiska(db_session, atrapa, faktura_id, odpowiedz, zapisane):
    faktura = _rekord(db_session, faktura_id)
    faktura.status_ksef = StatusKsef.WYSYLANIE_W_TOKU
    faktura.ksef_numer_ref_sesji = "SESJA-STARA"
    faktura.ksef_numer_ref_faktury = "DOK-STARY"
    db_session.commit()
    if odpowiedz:
        atrapa.nadpisz["status"] = odpowiedz

    _sprawdz(db_session, faktura_id)

    assert _rekord(db_session, faktura_id).ksef_srodowisko == zapisane


def test_api_faktury_zwraca_srodowisko(client, atrapa, faktura_id):
    assert client.get(f"/faktury/{faktura_id}").json()["ksef_srodowisko"] is None

    client.post(f"/faktury/{faktura_id}/ksef/wyslij")

    assert client.get(f"/faktury/{faktura_id}").json()["ksef_srodowisko"] == "testowe"


# -- Rownoleglosc: prawdziwe commity i osobne polaczenia, wiec osobna baza. --


@pytest.fixture
def baza_rownolegla():
    url = make_url(TEST_DATABASE_URL).set(database="faktury_pro_test_ksef")
    url = url.render_as_string(hide_password=False)
    migruj_baze(url)
    silnik = create_engine(url)
    tabele = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)

    def wyczysc():
        with silnik.begin() as polaczenie:
            polaczenie.execute(text(f"TRUNCATE {tabele} RESTART IDENTITY CASCADE"))

    wyczysc()
    with Session(silnik) as db:
        db.add(Firma(nazwa="Testowa Firma Sp. z o.o.", nip="1234563218"))
        db.commit()
        faktura_id = _wystawiona(db)
    yield silnik, faktura_id
    wyczysc()
    silnik.dispose()


def _w_watku(silnik, funkcja, wyniki):
    def cel():
        with Session(silnik) as db:
            try:
                wyniki.append(funkcja(db))
            except Exception as e:
                wyniki.append(e)

    watek = threading.Thread(target=cel)
    watek.start()
    return watek


def _wstrzymaj_po_wstepnym_sprawdzeniu(monkeypatch, liczba):
    """Zatrzymuje watki miedzy pierwszym odczytem faktury a jej przejeciem."""
    bariera = threading.Barrier(liczba, timeout=10)
    budowanie = ksef_service.zbuduj_fa3_xml

    def czekaj_i_buduj(faktura):
        bariera.wait()
        return budowanie(faktura)

    monkeypatch.setattr(ksef_service, "zbuduj_fa3_xml", czekaj_i_buduj)
    return bariera


@pytest.mark.parametrize("straznik_w_pamieci", [True, False])
def test_dwie_rownolegle_wysylki_to_jeden_dokument(
    monkeypatch, atrapa, baza_rownolegla, straznik_w_pamieci
):
    silnik, faktura_id = baza_rownolegla
    if not straznik_w_pamieci:
        # Sama baza musi wystarczyc.
        monkeypatch.setattr(ksef_service, "_wylacznosc", lambda _: nullcontext())
    _wstrzymaj_po_wstepnym_sprawdzeniu(monkeypatch, 2)
    wyniki = []

    watki = [_w_watku(silnik, lambda db: _wyslij(db, faktura_id), wyniki) for _ in range(2)]
    for watek in watki:
        watek.join(timeout=30)

    odmowy = [w for w in wyniki if isinstance(w, HTTPException)]
    assert len(wyniki) == 2 and len(odmowy) == 1, wyniki
    assert atrapa.ile("wyslanie") == 1


def test_wysylka_pojedyncza_i_zbiorcza_to_jeden_dokument(monkeypatch, atrapa, baza_rownolegla):
    silnik, faktura_id = baza_rownolegla
    _wstrzymaj_po_wstepnym_sprawdzeniu(monkeypatch, 2)
    wyniki = []

    watki = [
        _w_watku(silnik, lambda db: _wyslij(db, faktura_id), wyniki),
        _w_watku(
            silnik, lambda db: ksef_service.wyslij_faktury_zbiorczo(db, [faktura_id]), wyniki
        ),
    ]
    for watek in watki:
        watek.join(timeout=30)

    assert len(wyniki) == 2
    assert atrapa.ile("wyslanie") == 1


def test_anulowanie_przed_przejeciem_blokuje_wysylke(monkeypatch, atrapa, baza_rownolegla):
    silnik, faktura_id = baza_rownolegla
    po_sprawdzeniu, anulowano = threading.Event(), threading.Event()
    budowanie = ksef_service.zbuduj_fa3_xml

    def czekaj_i_buduj(faktura):
        po_sprawdzeniu.set()
        assert anulowano.wait(timeout=10)
        return budowanie(faktura)

    monkeypatch.setattr(ksef_service, "zbuduj_fa3_xml", czekaj_i_buduj)
    wyniki = []
    watek = _w_watku(silnik, lambda db: _wyslij(db, faktura_id), wyniki)

    assert po_sprawdzeniu.wait(timeout=10)
    with Session(silnik) as db:
        faktury_service.zmien_status_faktury(db, faktura_id, StatusFaktury.ANULOWANA)
    anulowano.set()
    watek.join(timeout=30)

    assert isinstance(wyniki[0], HTTPException) and wyniki[0].status_code == 400
    assert atrapa.wywolania == []

def test_w_trakcie_wysylki_wiersz_nie_jest_zablokowany_a_anulowanie_odmawia(
    atrapa, baza_rownolegla
):
    silnik, faktura_id = baza_rownolegla
    sprawdzone = []

    def w_trakcie_wysylania():
        with Session(silnik) as db:
            db.execute(select(Faktura.id).where(Faktura.id == faktura_id).with_for_update(nowait=True))
            db.rollback()
            _oczekuj_odmowy(
                lambda: faktury_service.zmien_status_faktury(
                    db, faktura_id, StatusFaktury.ANULOWANA
                ),
                400,
            )
        sprawdzone.append(True)
        return Odpowiedz({"referenceNumber": "DOK"}, 202)

    atrapa.nadpisz["wyslanie"] = w_trakcie_wysylania

    with Session(silnik) as db:
        assert _wyslij(db, faktura_id)["status_ksef"] == "przyjeta"
    assert sprawdzone == [True]

@pytest.mark.parametrize(
    "operacja",
    [
        lambda: api_client.wyslij_fakture_do_ksef(1),
        lambda: api_client.sprawdz_status_ksef(1),
        lambda: api_client.wyslij_faktury_zbiorczo([1]),
    ],
)
def test_gui_po_przekroczeniu_czasu_nie_sugeruje_porazki(monkeypatch, operacja):
    def przekroczony_czas(*args, **kwargs):
        raise requests.exceptions.ReadTimeout()

    monkeypatch.setattr(api_client.requests, "request", przekroczony_czas)

    with pytest.raises(api_client.ApiError) as blad:
        operacja()

    assert "może nadal być w toku" in blad.value.komunikat
