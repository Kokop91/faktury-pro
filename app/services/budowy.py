from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.orm import Session

from app.models import Budowa, DokumentMagazynowy, Firma, Oferta, PozycjaDokumentuMagazynowego
from app.models.enums import StatusBudowy, TypDokumentuMagazynowego
from app.schemas.budowa import (
    BudowaCreate,
    BudowaOut,
    BudowaPodsumowanieOut,
    BudowaUpdate,
    DokumentBudowyOut,
    OfertaBudowyOut,
)


def _pobierz_jedyna_firme(db: Session) -> Firma:
    firmy = db.execute(select(Firma)).scalars().all()
    if len(firmy) != 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Brak skonfigurowanej firmy (lub jest ich wiecej niz jedna) - "
                "dodaj dokladnie jeden rekord Firma przed utworzeniem budowy."
            ),
        )
    return firmy[0]


def _zaokraglij_do_grosza(wartosc: Decimal) -> int:
    return int(wartosc.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def pobierz_budowe(db: Session, budowa_id: int) -> Budowa:
    budowa = db.get(Budowa, budowa_id)
    if budowa is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nie znaleziono budowy o podanym id.",
        )
    return budowa


def lista_budow(
    db: Session,
    skip: int,
    limit: int,
    tylko_aktywne: bool,
    fraza: str | None = None,
) -> list[Budowa]:
    zapytanie = select(Budowa)
    if tylko_aktywne:
        zapytanie = zapytanie.where(Budowa.status == StatusBudowy.AKTYWNA)
    if fraza:
        zapytanie = zapytanie.where(Budowa.nazwa.ilike(f"{fraza}%"))
    zapytanie = zapytanie.order_by(Budowa.nazwa).offset(skip).limit(limit)
    return list(db.execute(zapytanie).scalars().all())


def utworz_budowe(db: Session, dane: BudowaCreate) -> Budowa:
    firma = _pobierz_jedyna_firme(db)
    budowa = Budowa(firma_id=firma.id, **dane.model_dump())
    db.add(budowa)
    db.commit()
    db.refresh(budowa)
    return budowa


def aktualizuj_budowe(db: Session, budowa_id: int, dane: BudowaUpdate) -> Budowa:
    budowa = pobierz_budowe(db, budowa_id)
    zmiany = dane.model_dump(exclude_unset=True)
    for pole, wartosc in zmiany.items():
        setattr(budowa, pole, wartosc)
    db.commit()
    db.refresh(budowa)
    return budowa


def usun_budowe(db: Session, budowa_id: int) -> None:
    """Soft-delete (mirror klienci_service.usun_klienta) - budowa moze miec
    powiazane dokumenty magazynowe/oferty, wiec fizyczne usuniecie zerwaloby
    integralnosc danych historycznych."""
    budowa = pobierz_budowe(db, budowa_id)
    budowa.status = StatusBudowy.ZAKONCZONA
    db.commit()


def podsumowanie_budowy(db: Session, budowa_id: int) -> BudowaPodsumowanieOut:
    """Suma wartosci wydanego towaru (dokumenty WZ) jest SZACUNKIEM liczonym
    z aktualnej ceny katalogowej produktu, nie prawdziwej wartosci z dnia
    wydania - PozycjaDokumentuMagazynowego nie ma wlasnej ceny sprzedazy
    (tylko opcjonalna cene zakupu, uzywana przy PZ). Zaznaczone w nazwie pola
    schematu ('suma_wartosci_wydanego_towaru_grosze') i w UI jako szacunek."""
    budowa = pobierz_budowe(db, budowa_id)

    dokumenty = (
        db.execute(
            select(DokumentMagazynowy)
            .options(
                selectinload(DokumentMagazynowy.pozycje).selectinload(
                    PozycjaDokumentuMagazynowego.produkt
                )
            )
            .where(DokumentMagazynowy.budowa_id == budowa_id)
            .order_by(DokumentMagazynowy.data_dokumentu.desc())
        )
        .scalars()
        .all()
    )

    wiersze_dokumentow: list[DokumentBudowyOut] = []
    suma_wz_grosze = 0
    for dokument in dokumenty:
        if dokument.pozycje:
            wartosc_grosze = sum(
                _zaokraglij_do_grosza(pozycja.ilosc * pozycja.produkt.cena_netto_grosze)
                for pozycja in dokument.pozycje
            )
        else:
            wartosc_grosze = 0
        wiersze_dokumentow.append(
            DokumentBudowyOut(
                id=dokument.id,
                typ=dokument.typ,
                numer=dokument.numer,
                data_dokumentu=dokument.data_dokumentu,
                wartosc_grosze=wartosc_grosze,
            )
        )
        if dokument.typ == TypDokumentuMagazynowego.WZ:
            suma_wz_grosze += wartosc_grosze

    oferty = (
        db.execute(
            select(Oferta)
            .options(selectinload(Oferta.pozycje), selectinload(Oferta.klient))
            .where(Oferta.budowa_id == budowa_id)
            .order_by(Oferta.data_wystawienia.desc())
        )
        .scalars()
        .all()
    )
    wiersze_ofert = [
        OfertaBudowyOut(
            id=oferta.id,
            numer=oferta.numer,
            data_wystawienia=oferta.data_wystawienia,
            klient_nazwa=oferta.klient.nazwa,
            status=oferta.status,
            suma_brutto_grosze=oferta.suma_brutto_grosze,
        )
        for oferta in oferty
    ]
    suma_ofert_grosze = sum(oferta.suma_brutto_grosze for oferta in oferty)

    return BudowaPodsumowanieOut(
        budowa=BudowaOut.model_validate(budowa),
        dokumenty_magazynowe=wiersze_dokumentow,
        suma_wartosci_wydanego_towaru_grosze=suma_wz_grosze,
        oferty=wiersze_ofert,
        suma_ofert_grosze=suma_ofert_grosze,
    )
