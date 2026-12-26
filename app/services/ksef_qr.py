"""KOD I KSeF - link weryfikacyjny i kod QR na wydruk faktury.

Zrodlo: github.com/CIRFMF/ksef-docs, kody-qr.md (sprawdzone 2026-12-26):
{host}/invoice/{NIP sprzedawcy}/{P_1 jako DD-MM-RRRR}/{SHA-256 pliku, Base64URL}
NIP i date bierzemy z zapisanego XML, nie z biezacych danych firmy - link ma
odpowiadac dokumentowi, ktory jest w KSeF.
"""
import base64
import hashlib
from datetime import date

import segno
from lxml import etree

from app.services.ksef_fa3_builder import TNS

ADRESY_QR = {
    "testowe": "https://qr-test.ksef.mf.gov.pl",
    "produkcyjne": "https://qr.ksef.mf.gov.pl",
}


def dane_z_xml(xml: bytes) -> tuple[str, date, str]:
    """(NIP sprzedawcy, data wystawienia P_1, numer faktury P_2)."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    root = etree.fromstring(xml, parser)
    ns = {"f": TNS}
    nip = root.findtext("f:Podmiot1/f:DaneIdentyfikacyjne/f:NIP", namespaces=ns)
    data = root.findtext("f:Fa/f:P_1", namespaces=ns)
    numer = root.findtext("f:Fa/f:P_2", namespaces=ns)
    if not (nip and data and numer):
        raise ValueError("XML nie zawiera NIP sprzedawcy, P_1 lub P_2.")
    return nip, date.fromisoformat(data), numer


def kwota_brutto_z_xml(xml: bytes) -> str:
    """P_15 tak, jak zapisana w pliku."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    return etree.fromstring(xml, parser).findtext("f:Fa/f:P_15", namespaces={"f": TNS})


def link_weryfikacyjny(xml: bytes, srodowisko: str) -> str:
    nip, data_wystawienia, _ = dane_z_xml(xml)
    skrot = base64.urlsafe_b64encode(hashlib.sha256(xml).digest()).rstrip(b"=").decode("ascii")
    return f"{ADRESY_QR[srodowisko]}/invoice/{nip}/{data_wystawienia:%d-%m-%Y}/{skrot}"


def qr_data_uri(tresc: str) -> str:
    # micro=False: czytniki telefonow nie obsluguja Micro QR.
    return segno.make(tresc, error="m", micro=False).png_data_uri(scale=5, border=4)
