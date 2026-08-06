from pydantic import BaseModel

from app.models.enums import (
    StatusBudowy,
    StatusFaktury,
    StatusOferty,
    StatusZamowieniaDoDostawcy,
    TypDokumentuMagazynowego,
    TypKontrahenta,
)


class WynikFakturyOut(BaseModel):
    id: int
    numer: str
    klient_nazwa: str
    status: StatusFaktury


class WynikOfertyOut(BaseModel):
    id: int
    numer: str
    klient_nazwa: str
    status: StatusOferty


class WynikDokumentuMagazynowegoOut(BaseModel):
    id: int
    numer: str
    typ: TypDokumentuMagazynowego


class WynikZamowieniaOut(BaseModel):
    id: int
    numer: str
    dostawca_nazwa: str
    status: StatusZamowieniaDoDostawcy


class WynikKlientaOut(BaseModel):
    id: int
    nazwa: str
    typ_kontrahenta: TypKontrahenta


class WynikBudowyOut(BaseModel):
    id: int
    nazwa: str
    status: StatusBudowy


class WynikWyszukiwaniaOut(BaseModel):
    faktury: list[WynikFakturyOut]
    oferty: list[WynikOfertyOut]
    dokumenty_magazynowe: list[WynikDokumentuMagazynowegoOut]
    zamowienia_do_dostawcy: list[WynikZamowieniaOut]
    klienci: list[WynikKlientaOut]
    budowy: list[WynikBudowyOut]
