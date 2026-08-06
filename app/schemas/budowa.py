from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import StatusBudowy, TypDokumentuMagazynowego, StatusOferty


class BudowaBase(BaseModel):
    nazwa: str = Field(min_length=1, max_length=255)
    adres: str | None = Field(default=None, max_length=255)
    opis: str | None = Field(default=None, max_length=5000)
    status: StatusBudowy = StatusBudowy.AKTYWNA
    data_rozpoczecia: date | None = None


class BudowaCreate(BudowaBase):
    pass


class BudowaUpdate(BaseModel):
    nazwa: str | None = Field(default=None, min_length=1, max_length=255)
    adres: str | None = Field(default=None, max_length=255)
    opis: str | None = Field(default=None, max_length=5000)
    status: StatusBudowy | None = None
    data_rozpoczecia: date | None = None


class BudowaOut(BudowaBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    firma_id: int
    utworzono: datetime
    zaktualizowano: datetime


class DokumentBudowyOut(BaseModel):
    """Jeden wiersz tabeli 'Dokumenty magazynowe' w szczegolach budowy -
    wartosc_grosze to SZACUNEK z aktualnych cen katalogowych (WZ nie ma
    wlasnej ceny sprzedazy, patrz app/services/budowy.py:podsumowanie_budowy),
    None gdy dokument nie ma zadnych pozycji z policzalna cena."""

    id: int
    typ: TypDokumentuMagazynowego
    numer: str
    data_dokumentu: date
    wartosc_grosze: int | None


class OfertaBudowyOut(BaseModel):
    id: int
    numer: str
    data_wystawienia: date
    klient_nazwa: str
    status: StatusOferty
    suma_brutto_grosze: int


class BudowaPodsumowanieOut(BaseModel):
    budowa: BudowaOut
    dokumenty_magazynowe: list[DokumentBudowyOut]
    suma_wartosci_wydanego_towaru_grosze: int
    oferty: list[OfertaBudowyOut]
    suma_ofert_grosze: int
