"""Fabryki danych testowych - budowane przez PRAWDZIWE funkcje serwisowe (nie
surowe wstawianie ORM), zeby przy okazji cwiczyc tez te sciezki tworzenia.
Kazda wymaga, zeby w sesji istnial juz dokladnie jeden wiersz Firma (patrz
`seed_firma` w conftest.py) - dokladnie tak, jak wymagaja tego same serwisy.
"""

from itertools import count

from sqlalchemy.orm import Session

from app.models import Klient, Magazyn, Produkt
from app.models.enums import StawkaVat, TypKontrahenta
from app.schemas.klient import KlientCreate
from app.schemas.magazyn import MagazynCreate, ProduktCreate
from app.services import klienci as klienci_service
from app.services import magazyn_service

_licznik = count(1)


def _unikalna_nazwa(prefiks: str) -> str:
    return f"{prefiks} testowy {next(_licznik)}"


def build_produkt(
    db: Session,
    *,
    nazwa: str | None = None,
    jednostka_miary: str = "szt",
    cena_netto_grosze: int = 10_000,
    jest_magazynowy: bool = True,
    domyslna_stawka_vat: StawkaVat = StawkaVat.STAWKA_23,
    objety_zalacznikiem_15: bool = False,
    kod_pkwiu_cn: str | None = None,
    koszt_zakupu_grosze: int | None = None,
) -> Produkt:
    dane = ProduktCreate(
        nazwa=nazwa or _unikalna_nazwa("Produkt"),
        jednostka_miary=jednostka_miary,
        cena_netto_grosze=cena_netto_grosze,
        jest_magazynowy=jest_magazynowy,
        domyslna_stawka_vat=domyslna_stawka_vat,
        objety_zalacznikiem_15=objety_zalacznikiem_15,
        kod_pkwiu_cn=kod_pkwiu_cn,
        koszt_zakupu_grosze=koszt_zakupu_grosze,
    )
    return magazyn_service.utworz_produkt(db, dane)


def build_magazyn(
    db: Session, *, nazwa: str | None = None, lokalizacja: str | None = None, kod: str | None = None
) -> Magazyn:
    dane = MagazynCreate(nazwa=nazwa or _unikalna_nazwa("Magazyn"), lokalizacja=lokalizacja, kod=kod)
    return magazyn_service.utworz_magazyn(db, dane)


def build_klient(
    db: Session,
    *,
    nazwa: str | None = None,
    nip: str | None = "5252399825",
    typ_kontrahenta: TypKontrahenta = TypKontrahenta.KLIENT,
    domyslny_termin_platnosci_dni: int = 14,
) -> Klient:
    dane = KlientCreate(
        nazwa=nazwa or _unikalna_nazwa("Klient"),
        nip=nip,
        typ_kontrahenta=typ_kontrahenta,
        domyslny_termin_platnosci_dni=domyslny_termin_platnosci_dni,
    )
    return klienci_service.utworz_klienta(db, dane)


def build_kontrahent(db: Session, **overrides) -> Klient:
    overrides.setdefault("typ_kontrahenta", TypKontrahenta.DOSTAWCA)
    return build_klient(db, **overrides)
