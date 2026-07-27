from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import StatusZamowieniaDoDostawcy, StawkaVat


class PozycjaZamowieniaCreate(BaseModel):
    nazwa: str = Field(min_length=1, max_length=500)
    ilosc: Decimal = Field(gt=0)
    jednostka_miary: str = Field(min_length=1, max_length=20)
    cena_netto_grosze: int = Field(gt=0)
    stawka_vat: StawkaVat


class PozycjaZamowieniaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nazwa: str
    ilosc: Decimal
    jednostka_miary: str
    cena_netto_grosze: int
    stawka_vat: StawkaVat
    wartosc_netto_grosze: int
    wartosc_vat_grosze: int
    wartosc_brutto_grosze: int


class ZamowienieDoDostawcyCreate(BaseModel):
    dostawca_id: int
    data_wystawienia: date
    termin_realizacji: date
    waluta: str | None = Field(default=None, min_length=3, max_length=3)
    kurs_waluty: Decimal = Field(default=Decimal("1"), gt=0)
    miejsce_dostawy: str | None = Field(default=None, max_length=500)
    pozycje: list[PozycjaZamowieniaCreate] = Field(default_factory=list)

    @model_validator(mode="after")
    def _sprawdz_pozycje(self) -> "ZamowienieDoDostawcyCreate":
        if not self.pozycje:
            raise ValueError("Zamówienie do dostawcy musi mieć co najmniej jedną pozycję.")
        return self


class ZamowienieDoDostawcyUpdate(BaseModel):
    """Edycja mozliwa TYLKO w statusie 'robocze' (patrz
    app/services/zamowienia_do_dostawcy.py:aktualizuj_zamowienie) - mirror
    app/schemas/oferta.py:OfertaUpdate."""

    dostawca_id: int | None = None
    data_wystawienia: date | None = None
    termin_realizacji: date | None = None
    waluta: str | None = Field(default=None, min_length=3, max_length=3)
    kurs_waluty: Decimal | None = Field(default=None, gt=0)
    miejsce_dostawy: str | None = Field(default=None, max_length=500)
    pozycje: list[PozycjaZamowieniaCreate] | None = None


class ZamowienieDoDostawcyStatusUpdate(BaseModel):
    status: StatusZamowieniaDoDostawcy


class ZamowienieDoDostawcyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    numer: str
    dostawca_id: int
    data_wystawienia: date
    termin_realizacji: date
    waluta: str
    kurs_waluty: Decimal
    miejsce_dostawy: str | None
    status: StatusZamowieniaDoDostawcy
    pozycje: list[PozycjaZamowieniaOut]
    suma_netto_grosze: int
    suma_vat_grosze: int
    suma_brutto_grosze: int
    # Ustawiane recznie w zbuduj_zamowienie_out (nie jest to bezposredni
    # atrybut modelu) - mirror OfertaOut.faktura_wygenerowana_id, do
    # zabezpieczenia GUI przed wygenerowaniem drugiego PZ z tego samego ZDD.
    dokument_wygenerowany_id: int | None = None
    utworzono: datetime
    zaktualizowano: datetime
