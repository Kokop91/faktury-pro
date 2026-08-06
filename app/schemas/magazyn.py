from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import StatusDokumentuMagazynowego, StawkaVat, TypDokumentuMagazynowego
from app.schemas.budowa import BudowaOut


class ProduktBase(BaseModel):
    nazwa: str = Field(min_length=1, max_length=255)
    jednostka_miary: str = Field(min_length=1, max_length=20)
    cena_netto_grosze: int = Field(ge=0)
    # Faza 25 - koszt zakupu/wytworzenia jednostkowy, opcjonalny. None = appka
    # nie zna kosztu tego produktu, pomijany w rentownosc_service, nigdy
    # traktowany jako 0.
    koszt_zakupu_grosze: int | None = Field(default=None, ge=0)
    domyslna_stawka_vat: StawkaVat = StawkaVat.STAWKA_23
    jest_magazynowy: bool
    objety_zalacznikiem_15: bool = False
    # Faza 29 - opcjonalny kod PKWiU/CN, patrz app/models/produkt.py.
    kod_pkwiu_cn: str | None = Field(default=None, max_length=50)


class ProduktCreate(ProduktBase):
    pass


class ProduktOut(ProduktBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    firma_id: int
    aktywny: bool
    utworzono: datetime
    zaktualizowano: datetime


class ProduktKosztZakupuUpdate(BaseModel):
    koszt_zakupu_grosze: int | None = Field(default=None, ge=0)


class ProduktImportWiersz(BaseModel):
    """Jeden wiersz importu CSV (Faza 26) - patrz KlientImportWiersz
    (app/schemas/klient.py) po uzasadnienie, dlaczego wszystkie pola sa tu
    opcjonalne mimo ze ProduktCreate wymaga wiekszosci z nich. GUI (gui/windows/
    dialog_importu_produktow.py) rozpoznaje towar/usluge z tekstu kolumny (jesli
    zmapowana) albo stosuje domyslny wybrany typ - `jest_magazynowy` przychodzi
    tu juz jako gotowy bool, nigdy surowy tekst."""

    numer_wiersza: int
    nazwa: str | None = None
    jednostka_miary: str | None = None
    cena_netto_grosze: int | None = None
    koszt_zakupu_grosze: int | None = None
    domyslna_stawka_vat: str | None = None
    jest_magazynowy: bool | None = None
    objety_zalacznikiem_15: bool | None = None


class ProduktImportWynik(BaseModel):
    numer_wiersza: int
    sukces: bool
    komunikat: str | None = None
    produkt: ProduktOut | None = None


class MagazynBase(BaseModel):
    nazwa: str = Field(min_length=1, max_length=255)
    lokalizacja: str | None = Field(default=None, max_length=500)
    # Faza 29 - krotki symbol magazynu, patrz app/models/magazyn.py.
    kod: str | None = Field(default=None, max_length=20)


class MagazynCreate(MagazynBase):
    pass


class MagazynOut(MagazynBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    firma_id: int
    aktywny: bool
    utworzono: datetime
    zaktualizowano: datetime


class StanMagazynowyOut(BaseModel):
    """Budowany recznie w serwisie (nie przez from_attributes) - produkt_nazwa/
    jednostka_miary/magazyn_nazwa nie sa bezposrednimi atrybutami StanMagazynowy,
    tylko pochodza z zaladowanych relacji produkt/magazyn."""

    id: int
    produkt_id: int
    magazyn_id: int
    produkt_nazwa: str
    jednostka_miary: str
    magazyn_nazwa: str
    ilosc: Decimal
    stan_minimalny: Decimal | None
    ponizej_minimum: bool


class PozycjaDokumentuMagazynowegoCreate(BaseModel):
    produkt_id: int
    ilosc: Decimal = Field(gt=0)
    notatka: str | None = Field(default=None, max_length=500)
    # Faza 27 - sensowne wylacznie dla PZ (patrz uzasadnienie w modelu), ale
    # pole jest tu wspolne dla wszystkich typow dokumentu - appka nie odrzuca
    # go dla WZ/PW/RW/MM, po prostu rentownosc_service go wtedy ignoruje.
    cena_zakupu_netto_grosze: int | None = Field(default=None, ge=0)


class PozycjaDokumentuMagazynowegoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    produkt_id: int
    ilosc: Decimal
    notatka: str | None
    cena_zakupu_netto_grosze: int | None


class DokumentMagazynowyCreate(BaseModel):
    typ: TypDokumentuMagazynowego
    data_dokumentu: date
    magazyn_zrodlowy_id: int | None = None
    magazyn_docelowy_id: int | None = None
    faktura_powiazana_id: int | None = None
    # Wzajemnie wykluczajace sie z faktura_powiazana_id - patrz uzasadnienie w
    # app/models/dokument_magazynowy.py. Wypelniane przez GUI TYLKO gdy numer
    # zostal wpisany, ale nie dopasowany do zadnej faktury w systemie.
    numer_faktury_tekst: str | None = Field(default=None, max_length=100)
    # Faza 29 - kontrahent (odbiorca dla WZ / dostawca dla PZ, patrz
    # app/models/dokument_magazynowy.py), "budowa" (tylko WZ, Faza 31 - FK do
    # app/models/budowa.py) i "uwagi" (wszystkie typy) - wszystkie opcjonalne.
    kontrahent_id: int | None = None
    budowa_id: int | None = None
    uwagi: str | None = Field(default=None, max_length=5000)
    # Faza 29 - ustawiane WYLACZNIE przez formularz_pz_z_zamowienia.py (mirror
    # formularz_wz_z_faktury.py z Fazy 19), niezmienne po utworzeniu (patrz
    # DokumentMagazynowyUpdate - celowo brak tego pola tam).
    zamowienie_zrodlowe_id: int | None = None
    pozycje: list[PozycjaDokumentuMagazynowegoCreate] = Field(min_length=1)


class DokumentMagazynowyUpdate(BaseModel):
    """Edycja mozliwa TYLKO w statusie 'roboczy' (patrz
    app/services/magazyn_service.py:aktualizuj_dokument_magazynowy). Celowo
    WAZSZY zakres niz Create - typ/magazyn_zrodlowy_id/magazyn_docelowy_id sa
    niezmienne po utworzeniu (zmiana magazynu wymagalaby cofniecia efektu w
    JEDNYM magazynie i naliczenia w INNYM, co jest oddzielnym, wiekszym
    tematem niz "popraw pomylke w ilosci/cenie") - do zmiany magazynu appka
    dalej wymaga usuniecia i utworzenia dokumentu od nowa, jak dzis."""

    data_dokumentu: date | None = None
    kontrahent_id: int | None = None
    budowa_id: int | None = None
    uwagi: str | None = Field(default=None, max_length=5000)
    pozycje: list[PozycjaDokumentuMagazynowegoCreate] | None = Field(
        default=None, min_length=1
    )


class DokumentMagazynowyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    typ: TypDokumentuMagazynowego
    status: StatusDokumentuMagazynowego
    numer: str
    data_dokumentu: date
    magazyn_zrodlowy_id: int | None
    magazyn_docelowy_id: int | None
    faktura_powiazana_id: int | None
    numer_faktury_tekst: str | None
    kontrahent_id: int | None
    budowa_id: int | None
    budowa: BudowaOut | None
    uwagi: str | None
    zamowienie_zrodlowe_id: int | None
    pozycje: list[PozycjaDokumentuMagazynowegoOut]
    utworzono: datetime
    zaktualizowano: datetime


class UtworzenieDokumentuMagazynowegoOut(BaseModel):
    """Odpowiedz POST /dokumenty-magazynowe - poza utworzonym dokumentem zawiera
    ostrzezenia o zejsciu ponizej zera (tryb "ostrzegaj"), ktore nie maja sensu
    poza momentem tworzenia, wiec nie sa czescia DokumentMagazynowyOut (uzywanego
    tez przez GET)."""

    dokument: DokumentMagazynowyOut
    ostrzezenia: list[str] = Field(default_factory=list)


class RuchMagazynowyOut(BaseModel):
    dokument_id: int
    typ_dokumentu: TypDokumentuMagazynowego
    numer_dokumentu: str
    data_dokumentu: date
    produkt_id: int
    produkt_nazwa: str
    magazyn_id: int
    magazyn_nazwa: str
    zmiana_ilosci: Decimal
    notatka: str | None
    utworzono: datetime
