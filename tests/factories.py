"""Fabryki danych testowych - budowane przez PRAWDZIWE funkcje serwisowe (nie
surowe wstawianie ORM), zeby przy okazji cwiczyc tez te sciezki tworzenia.
Kazda wymaga, zeby w sesji istnial juz dokladnie jeden wiersz Firma (patrz
`seed_firma` w conftest.py) - dokladnie tak, jak wymagaja tego same serwisy.
"""

from datetime import date
from decimal import Decimal
from itertools import count

from sqlalchemy.orm import Session

from app.models import Budowa, Faktura, Klient, Magazyn, Oferta, Produkt, ZamowienieDoDostawcy
from app.models.enums import StawkaVat, TypKontrahenta
from app.schemas.budowa import BudowaCreate
from app.schemas.faktura import FakturaCreate, PozycjaFakturyCreate
from app.schemas.klient import KlientCreate
from app.schemas.magazyn import MagazynCreate, ProduktCreate
from app.schemas.oferta import OfertaCreate, PozycjaOfertyCreate
from app.schemas.zamowienie_do_dostawcy import PozycjaZamowieniaCreate, ZamowienieDoDostawcyCreate
from app.services import faktury as faktury_service
from app.services import klienci as klienci_service
from app.services import magazyn_service
from app.services import oferty as oferty_service
from app.services import zamowienia_do_dostawcy as zdd_service
from app.services.budowy import utworz_budowe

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


def build_budowa(db: Session, *, nazwa: str | None = None) -> Budowa:
    dane = BudowaCreate(nazwa=nazwa or _unikalna_nazwa("Budowa"))
    return utworz_budowe(db, dane)


def build_oferta(
    db: Session,
    *,
    klient: Klient | None = None,
    budowa_id: int | None = None,
    data_wystawienia: date | None = None,
    data_waznosci: date | None = None,
) -> Oferta:
    klient = klient or build_klient(db)
    dzis = date.today()
    dane = OfertaCreate(
        klient_id=klient.id,
        data_wystawienia=data_wystawienia or dzis,
        data_waznosci=data_waznosci or dzis,
        budowa_id=budowa_id,
        pozycje=[
            PozycjaOfertyCreate(
                nazwa=_unikalna_nazwa("Pozycja"),
                ilosc=Decimal("1"),
                jednostka_miary="szt",
                cena_netto_grosze=10_000,
                stawka_vat=StawkaVat.STAWKA_23,
            )
        ],
    )
    return oferty_service.utworz_oferte(db, dane)


def build_faktura(
    db: Session,
    *,
    klient: Klient | None = None,
    data_wystawienia: date | None = None,
    data_sprzedazy: date | None = None,
) -> Faktura:
    klient = klient or build_klient(db)
    dzis = date.today()
    dane = FakturaCreate(
        klient_id=klient.id,
        data_wystawienia=data_wystawienia or dzis,
        data_sprzedazy=data_sprzedazy or dzis,
        pozycje=[
            PozycjaFakturyCreate(
                nazwa=_unikalna_nazwa("Pozycja"),
                ilosc=Decimal("1"),
                jednostka_miary="szt",
                cena_netto_grosze=10_000,
                stawka_vat=StawkaVat.STAWKA_23,
            )
        ],
    )
    return faktury_service.utworz_fakture(db, dane)


def build_zamowienie_do_dostawcy(
    db: Session,
    *,
    dostawca: Klient | None = None,
    data_wystawienia: date | None = None,
    termin_realizacji: date | None = None,
) -> ZamowienieDoDostawcy:
    dostawca = dostawca or build_kontrahent(db)
    dzis = date.today()
    dane = ZamowienieDoDostawcyCreate(
        dostawca_id=dostawca.id,
        data_wystawienia=data_wystawienia or dzis,
        termin_realizacji=termin_realizacji or dzis,
        pozycje=[
            PozycjaZamowieniaCreate(
                nazwa=_unikalna_nazwa("Pozycja"),
                ilosc=Decimal("1"),
                jednostka_miary="szt",
                cena_netto_grosze=10_000,
                stawka_vat=StawkaVat.STAWKA_23,
            )
        ],
    )
    return zdd_service.utworz_zamowienie(db, dane)
