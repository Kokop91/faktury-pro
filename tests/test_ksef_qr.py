"""Zapis XML wysylki, KOD I na wydruku i tytul przelewu. KSeF jest atrapa."""

import base64
import hashlib
import importlib
import re

import pytest

from app.models import Faktura, StatusKsef
from app.services import ksef_qr, ksef_service, pdf
from gui.formatowanie import tytul_przelewu
from gui.windows.szczegoly_faktury import akcje_ksef
from tests.test_ksef_wysylka import (  # noqa: F401 - fixtures
    Odpowiedz,
    _rekord,
    _sprawdz,
    _wyslij,
    atrapa,
    faktura_id,
    odrzucona,
    zerwane,
)


def _skrot(xml: bytes) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(xml).digest()).decode().rstrip("=")


def _kontekst(db, faktura_id):
    db.expire_all()
    return pdf._zbuduj_kontekst(pdf._pobierz_fakture_do_pdf(db, faktura_id))


def _wyslany_xml(monkeypatch):
    """Zapamietuje bajty, ktore faktycznie zostaly zaszyfrowane i wyslane."""
    wyslane = []
    oryginal = ksef_service._zaszyfruj_aes256_cbc

    def szyfruj(dane, klucz, iv):
        wyslane.append(dane)
        return oryginal(dane, klucz, iv)

    monkeypatch.setattr(ksef_service, "_zaszyfruj_aes256_cbc", szyfruj)
    return wyslane


def test_zapisany_xml_to_wyslane_bajty_a_link_z_niego(monkeypatch, db_session, atrapa, faktura_id):
    wyslane = _wyslany_xml(monkeypatch)
    _wyslij(db_session, faktura_id)
    faktura = _rekord(db_session, faktura_id)
    assert faktura.ksef_xml == wyslane[0]

    nip = faktura.klient.firma.nip
    data = faktura.data_wystawienia.strftime("%d-%m-%Y")
    host = ksef_qr.ADRESY_QR[faktura.ksef_srodowisko]
    kontekst = _kontekst(db_session, faktura_id)
    assert kontekst["ksef_link"] == f"{host}/invoice/{nip}/{data}/{_skrot(wyslane[0])}"
    assert kontekst["ksef_qr_uri"].startswith("data:image/png;base64,")
    assert kontekst["ksef_numer"] == faktura.numer_ksef

    # Pozniejsza zmiana NIP firmy nie zmienia linku do dokumentu w KSeF.
    faktura.klient.firma.nip = "1111111111"
    db_session.commit()
    assert _kontekst(db_session, faktura_id)["ksef_link"] == kontekst["ksef_link"]

    html = pdf._jinja_env.get_template("warianty/klasyczny.html").render(
        **_kontekst(db_session, faktura_id)
    )
    assert f"Numer KSeF: {faktura.numer_ksef}" in html and 'class="ksef-qr"' in html
    assert pdf.generuj_pdf_faktury(db_session, faktura_id)[0].startswith(b"%PDF")


def test_odrzucona_i_niewyslana_nie_maja_qr(db_session, atrapa, faktura_id):
    assert _kontekst(db_session, faktura_id)["ksef_qr_uri"] is None
    atrapa.nadpisz["status"] = odrzucona
    _wyslij(db_session, faktura_id)
    kontekst = _kontekst(db_session, faktura_id)
    assert kontekst["ksef_qr_uri"] is None and kontekst["ksef_numer"] is None


def test_xml_zostaje_po_zerwanym_wysylaniu_i_qr_po_sprawdzeniu(db_session, atrapa, faktura_id):
    atrapa.nadpisz["wyslanie"] = zerwane
    _wyslij(db_session, faktura_id)
    xml = _rekord(db_session, faktura_id).ksef_xml
    assert xml
    assert _kontekst(db_session, faktura_id)["ksef_qr_uri"] is None
    atrapa.nadpisz["lista"] = Odpowiedz({"invoices": [{"referenceNumber": "DOK-SESJA-1"}]})
    _sprawdz(db_session, faktura_id)
    assert _kontekst(db_session, faktura_id)["ksef_link"].endswith(_skrot(xml))


def _przyjeta_sprzed_zapisu_xml(db, faktura_id) -> bytes:
    _wyslij(db, faktura_id)
    faktura = db.get(Faktura, faktura_id)
    xml, faktura.ksef_xml = faktura.ksef_xml, None
    faktura.ksef_numer_ref_sesji = faktura.ksef_numer_ref_faktury = None
    db.commit()
    return xml


def _atrapa_pobrania(monkeypatch, atrapa, tresc: bytes):
    def wywolaj(metoda, url, **kwargs):
        if "/invoices/ksef/" in url:
            odpowiedz = Odpowiedz()
            odpowiedz.content = tresc
            return odpowiedz
        return atrapa(metoda, url, **kwargs)

    monkeypatch.setattr(ksef_service.requests, "request", wywolaj)


def test_stara_przyjeta_dociaga_xml_z_ksef(monkeypatch, db_session, atrapa, faktura_id):
    xml = _przyjeta_sprzed_zapisu_xml(db_session, faktura_id)
    assert _kontekst(db_session, faktura_id)["ksef_qr_uri"] is None
    assert _kontekst(db_session, faktura_id)["ksef_numer"]
    _atrapa_pobrania(monkeypatch, atrapa, xml)
    wynik = _sprawdz(db_session, faktura_id)
    assert wynik["powodzenie"], wynik
    assert _rekord(db_session, faktura_id).ksef_xml == xml
    assert _kontekst(db_session, faktura_id)["ksef_link"].endswith(_skrot(xml))


def test_obcy_dokument_z_ksef_nie_jest_zapisywany(monkeypatch, db_session, atrapa, faktura_id):
    xml = _przyjeta_sprzed_zapisu_xml(db_session, faktura_id)
    numer = _rekord(db_session, faktura_id).numer.encode()
    _atrapa_pobrania(monkeypatch, atrapa, xml.replace(b"<P_2>" + numer, b"<P_2>INNY"))
    wynik = _sprawdz(db_session, faktura_id)
    assert not wynik["powodzenie"]
    assert _rekord(db_session, faktura_id).ksef_xml is None
    assert _rekord(db_session, faktura_id).status_ksef == StatusKsef.PRZYJETA


@pytest.mark.parametrize(
    "ma_upo,ma_xml,sprawdz", [(True, True, False), (True, False, True), (False, True, True)]
)
def test_gui_proponuje_dociagniecie(ma_upo, ma_xml, sprawdz):
    faktura = {"status": "wystawiona", "status_ksef": "przyjeta",
               "ma_upo": ma_upo, "ma_xml_ksef": ma_xml}
    assert akcje_ksef(faktura) == (False, sprawdz)


def test_uszkodzony_xml_nie_blokuje_pdf(db_session, atrapa, faktura_id):
    _wyslij(db_session, faktura_id)
    _rekord(db_session, faktura_id).ksef_xml = b"<zepsuty"
    db_session.commit()
    kontekst = _kontekst(db_session, faktura_id)
    assert kontekst["ksef_qr_uri"] is None and kontekst["ksef_numer"]
    assert pdf.generuj_pdf_faktury(db_session, faktura_id)[0].startswith(b"%PDF")


@pytest.mark.parametrize("pole", ["P_1", "P_15"])
def test_inna_data_lub_kwota_z_ksef_nie_jest_zapisywana(
    monkeypatch, db_session, atrapa, faktura_id, pole
):
    xml = _przyjeta_sprzed_zapisu_xml(db_session, faktura_id)
    nowa = b"2001-01-01" if pole == "P_1" else b"999999.99"
    obcy = re.sub(rf"<{pole}>[^<]*<".encode(), f"<{pole}>".encode() + nowa + b"<", xml)
    assert obcy != xml
    _atrapa_pobrania(monkeypatch, atrapa, obcy)
    assert not _sprawdz(db_session, faktura_id)["powodzenie"]
    assert _rekord(db_session, faktura_id).ksef_xml is None


def test_bez_numerow_referencyjnych_przycisk_znika_po_pobraniu(
    monkeypatch, db_session, atrapa, faktura_id
):
    xml = _przyjeta_sprzed_zapisu_xml(db_session, faktura_id)
    _rekord(db_session, faktura_id).upo_xml = None
    db_session.commit()
    _atrapa_pobrania(monkeypatch, atrapa, xml)
    assert _sprawdz(db_session, faktura_id)["powodzenie"]
    faktura = {"status": "wystawiona", "status_ksef": "przyjeta", "ma_upo": False,
               "ma_xml_ksef": True, "mozna_pobrac_upo": False}
    assert akcje_ksef(faktura) == (False, False)


def test_qr_z_pdf_da_sie_odczytac(db_session, atrapa, faktura_id):
    cv2 = importlib.import_module("cv2")
    pdfium = importlib.import_module("pypdfium2")
    _wyslij(db_session, faktura_id)
    dokument = pdfium.PdfDocument(pdf.generuj_pdf_faktury(db_session, faktura_id)[0])
    odczyty = [
        cv2.QRCodeDetector().detectAndDecode(strona.render(scale=3).to_numpy()[:, :, :3].copy())[0]
        for strona in dokument
    ]
    assert _kontekst(db_session, faktura_id)["ksef_link"] in odczyty


def test_tytul_przelewu():
    numer = "1111111111-20260201-010080-BF9E95-23"
    assert tytul_przelewu("FV/1/2026", numer) == f"KSeF {numer}, faktura FV/1/2026"
    dlugi = tytul_przelewu("X" * 256, numer)
    assert len(dlugi) == 140 and numer in dlugi
