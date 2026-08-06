"""Globalna wyszukiwarka (Faza 31/32) - szescioma NIEZALEZNYMI zapytaniami
(bez UNION - ksztalt wyniku per typ jest inny), kazde ograniczone do
`limit_na_typ`. Dopasowanie WYLACZNIE od poczatku frazy (`ilike("fraza%")`),
swiadoma decyzja: uzywa istniejacych indeksow B-tree na kolumnach `numer`/
`nazwa` bez zadnych nowych rozszerzen Postgresa (brak pg_trgm w tym repo).
Fraza pasujaca tylko w SRODKU tekstu (nie na poczatku) celowo NIC nie zwraca -
patrz PLAN_PROJEKTU.md / decyzje tej fazy."""

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import (
    Budowa,
    DokumentMagazynowy,
    Faktura,
    Klient,
    Oferta,
    ZamowienieDoDostawcy,
)
from app.schemas.wyszukiwanie import (
    WynikBudowyOut,
    WynikDokumentuMagazynowegoOut,
    WynikFakturyOut,
    WynikKlientaOut,
    WynikOfertyOut,
    WynikWyszukiwaniaOut,
    WynikZamowieniaOut,
)

DLUGOSC_MINIMALNA_FRAZY = 2


def wyszukaj(db: Session, fraza: str, limit_na_typ: int = 8) -> WynikWyszukiwaniaOut:
    fraza = fraza.strip()
    if len(fraza) < DLUGOSC_MINIMALNA_FRAZY:
        return WynikWyszukiwaniaOut(
            faktury=[], oferty=[], dokumenty_magazynowe=[],
            zamowienia_do_dostawcy=[], klienci=[], budowy=[],
        )
    wzorzec = f"{fraza}%"

    faktury = db.execute(
        select(Faktura)
        .options(joinedload(Faktura.klient))
        .where(Faktura.numer.ilike(wzorzec))
        .order_by(Faktura.numer)
        .limit(limit_na_typ)
    ).scalars().all()

    oferty = db.execute(
        select(Oferta)
        .options(joinedload(Oferta.klient))
        .where(Oferta.numer.ilike(wzorzec))
        .order_by(Oferta.numer)
        .limit(limit_na_typ)
    ).scalars().all()

    dokumenty = db.execute(
        select(DokumentMagazynowy)
        .where(DokumentMagazynowy.numer.ilike(wzorzec))
        .order_by(DokumentMagazynowy.numer)
        .limit(limit_na_typ)
    ).scalars().all()

    zamowienia = db.execute(
        select(ZamowienieDoDostawcy)
        .options(joinedload(ZamowienieDoDostawcy.dostawca))
        .where(ZamowienieDoDostawcy.numer.ilike(wzorzec))
        .order_by(ZamowienieDoDostawcy.numer)
        .limit(limit_na_typ)
    ).scalars().all()

    klienci = db.execute(
        select(Klient)
        .where(Klient.nazwa.ilike(wzorzec))
        .order_by(Klient.nazwa)
        .limit(limit_na_typ)
    ).scalars().all()

    budowy = db.execute(
        select(Budowa)
        .where(Budowa.nazwa.ilike(wzorzec))
        .order_by(Budowa.nazwa)
        .limit(limit_na_typ)
    ).scalars().all()

    return WynikWyszukiwaniaOut(
        faktury=[
            WynikFakturyOut(id=f.id, numer=f.numer, klient_nazwa=f.klient.nazwa, status=f.status)
            for f in faktury
        ],
        oferty=[
            WynikOfertyOut(id=o.id, numer=o.numer, klient_nazwa=o.klient.nazwa, status=o.status)
            for o in oferty
        ],
        dokumenty_magazynowe=[
            WynikDokumentuMagazynowegoOut(id=d.id, numer=d.numer, typ=d.typ) for d in dokumenty
        ],
        zamowienia_do_dostawcy=[
            WynikZamowieniaOut(id=z.id, numer=z.numer, dostawca_nazwa=z.dostawca.nazwa, status=z.status)
            for z in zamowienia
        ],
        klienci=[
            WynikKlientaOut(id=k.id, nazwa=k.nazwa, typ_kontrahenta=k.typ_kontrahenta) for k in klienci
        ],
        budowy=[WynikBudowyOut(id=b.id, nazwa=b.nazwa, status=b.status) for b in budowy],
    )
