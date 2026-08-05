from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Klient, PozycjaZamowieniaDoDostawcy, ZamowienieDoDostawcy
from app.models.enums import (
    RodzajZdarzeniaHistorii,
    StatusZamowieniaDoDostawcy,
    TypDokumentuHistorii,
)
from app.schemas.zamowienie_do_dostawcy import (
    PozycjaZamowieniaCreate,
    ZamowienieDoDostawcyCreate,
    ZamowienieDoDostawcyOut,
    ZamowienieDoDostawcyUpdate,
)
from app.services import faktury as faktury_service
from app.services import historia_zmian_service
from app.services.numeracja_zdd import nastepny_numer_zdd

# Dozwolone przejscia statusu ZDD - mirror app/services/oferty.py:DOZWOLONE_PRZEJSCIA_STATUSU.
DOZWOLONE_PRZEJSCIA_STATUSU: dict[StatusZamowieniaDoDostawcy, set[StatusZamowieniaDoDostawcy]] = {
    StatusZamowieniaDoDostawcy.ROBOCZE: {
        StatusZamowieniaDoDostawcy.WYSLANE,
        StatusZamowieniaDoDostawcy.ANULOWANE,
    },
    StatusZamowieniaDoDostawcy.WYSLANE: {
        StatusZamowieniaDoDostawcy.ZREALIZOWANE,
        StatusZamowieniaDoDostawcy.ANULOWANE,
    },
    StatusZamowieniaDoDostawcy.ZREALIZOWANE: set(),
    StatusZamowieniaDoDostawcy.ANULOWANE: set(),
}


def _zaokraglij_do_grosza(wartosc: Decimal) -> int:
    return int(wartosc.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _przelicz_pozycje(
    pozycje_in: list[PozycjaZamowieniaCreate],
) -> list[PozycjaZamowieniaDoDostawcy]:
    """Przelicza netto/VAT/brutto pozycji po stronie serwera - mirror
    app/services/oferty.py:_przelicz_pozycje (swiadoma duplikacja, ten sam
    wzorzec co powielenie miedzy faktury.py i oferty.py)."""
    pozycje = []
    for pozycja_in in pozycje_in:
        wartosc_netto_grosze = _zaokraglij_do_grosza(
            Decimal(pozycja_in.cena_netto_grosze) * pozycja_in.ilosc
        )
        udzial_vat = faktury_service.UDZIAL_STAWKI_VAT[pozycja_in.stawka_vat]
        wartosc_vat_grosze = _zaokraglij_do_grosza(
            Decimal(wartosc_netto_grosze) * udzial_vat
        )
        wartosc_brutto_grosze = wartosc_netto_grosze + wartosc_vat_grosze

        pozycje.append(
            PozycjaZamowieniaDoDostawcy(
                nazwa=pozycja_in.nazwa,
                ilosc=pozycja_in.ilosc,
                jednostka_miary=pozycja_in.jednostka_miary,
                cena_netto_grosze=pozycja_in.cena_netto_grosze,
                stawka_vat=pozycja_in.stawka_vat,
                wartosc_netto_grosze=wartosc_netto_grosze,
                wartosc_vat_grosze=wartosc_vat_grosze,
                wartosc_brutto_grosze=wartosc_brutto_grosze,
            )
        )
    return pozycje


def _pobierz_dostawce_lub_404(db: Session, dostawca_id: int) -> Klient:
    dostawca = db.get(Klient, dostawca_id)
    if dostawca is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nie znaleziono kontrahenta o podanym id.",
        )
    return dostawca


def pobierz_zamowienie(db: Session, zamowienie_id: int) -> ZamowienieDoDostawcy:
    zapytanie = (
        select(ZamowienieDoDostawcy)
        .options(
            selectinload(ZamowienieDoDostawcy.pozycje),
            selectinload(ZamowienieDoDostawcy.dokumenty_wygenerowane),
        )
        .where(ZamowienieDoDostawcy.id == zamowienie_id)
    )
    zamowienie = db.execute(zapytanie).scalar_one_or_none()
    if zamowienie is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nie znaleziono zamówienia do dostawcy o podanym id.",
        )
    return zamowienie


def lista_zamowien(
    db: Session,
    skip: int,
    limit: int,
    status_filtr: StatusZamowieniaDoDostawcy | None,
    dostawca_id_filtr: int | None,
) -> list[ZamowienieDoDostawcy]:
    zapytanie = select(ZamowienieDoDostawcy).options(
        selectinload(ZamowienieDoDostawcy.pozycje),
        selectinload(ZamowienieDoDostawcy.dokumenty_wygenerowane),
    )
    if status_filtr is not None:
        zapytanie = zapytanie.where(ZamowienieDoDostawcy.status == status_filtr)
    if dostawca_id_filtr is not None:
        zapytanie = zapytanie.where(ZamowienieDoDostawcy.dostawca_id == dostawca_id_filtr)
    zapytanie = zapytanie.order_by(ZamowienieDoDostawcy.id.desc()).offset(skip).limit(limit)
    return list(db.execute(zapytanie).scalars().unique().all())


def utworz_zamowienie(
    db: Session, dane: ZamowienieDoDostawcyCreate
) -> ZamowienieDoDostawcy:
    dostawca = _pobierz_dostawce_lub_404(db, dane.dostawca_id)

    waluta = dane.waluta or dostawca.domyslna_waluta
    numer = nastepny_numer_zdd(db, dane.data_wystawienia.year, dane.data_wystawienia.month)
    pozycje = _przelicz_pozycje(dane.pozycje)

    zamowienie = ZamowienieDoDostawcy(
        numer=numer,
        dostawca_id=dostawca.id,
        data_wystawienia=dane.data_wystawienia,
        termin_realizacji=dane.termin_realizacji,
        waluta=waluta,
        kurs_waluty=dane.kurs_waluty,
        miejsce_dostawy=dane.miejsce_dostawy,
        status=StatusZamowieniaDoDostawcy.ROBOCZE,
        pozycje=pozycje,
    )

    db.add(zamowienie)
    db.flush()
    historia_zmian_service.zapisz_wpis(
        db,
        TypDokumentuHistorii.ZAMOWIENIE_DO_DOSTAWCY,
        zamowienie.id,
        RodzajZdarzeniaHistorii.UTWORZENIE,
        f"Utworzono zamówienie do dostawcy {zamowienie.numer} dla '{dostawca.nazwa}'.",
    )
    db.commit()
    db.refresh(zamowienie)
    return zamowienie


def aktualizuj_zamowienie(
    db: Session, zamowienie_id: int, dane: ZamowienieDoDostawcyUpdate
) -> ZamowienieDoDostawcy:
    zamowienie = pobierz_zamowienie(db, zamowienie_id)
    if zamowienie.status != StatusZamowieniaDoDostawcy.ROBOCZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Nie można edytować zamówienia w statusie '{zamowienie.status.value}' - "
                "edycja jest możliwa tylko dla zamówień w statusie 'robocze'."
            ),
        )

    zmiany = dane.model_dump(exclude_unset=True, exclude={"pozycje"})
    if "dostawca_id" in zmiany:
        _pobierz_dostawce_lub_404(db, zmiany["dostawca_id"])

    if dane.pozycje is not None and not dane.pozycje:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Zamówienie do dostawcy musi mieć co najmniej jedną pozycję.",
        )

    for pole, wartosc in zmiany.items():
        setattr(zamowienie, pole, wartosc)

    if dane.pozycje is not None:
        zamowienie.pozycje.clear()
        db.flush()
        zamowienie.pozycje.extend(_przelicz_pozycje(dane.pozycje))

    historia_zmian_service.zapisz_wpis(
        db,
        TypDokumentuHistorii.ZAMOWIENIE_DO_DOSTAWCY,
        zamowienie.id,
        RodzajZdarzeniaHistorii.EDYCJA,
        f"Zaktualizowano dane zamówienia {zamowienie.numer}.",
    )
    db.commit()
    db.refresh(zamowienie)
    return zamowienie


def zmien_status_zamowienia(
    db: Session, zamowienie_id: int, nowy_status: StatusZamowieniaDoDostawcy
) -> ZamowienieDoDostawcy:
    zamowienie = pobierz_zamowienie(db, zamowienie_id)
    if nowy_status == zamowienie.status:
        return zamowienie

    dozwolone = DOZWOLONE_PRZEJSCIA_STATUSU.get(zamowienie.status, set())
    if nowy_status not in dozwolone:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Nie można zmienić statusu z '{zamowienie.status.value}' "
                f"na '{nowy_status.value}'."
            ),
        )

    stary_status = zamowienie.status
    zamowienie.status = nowy_status
    rodzaj = (
        RodzajZdarzeniaHistorii.ANULOWANIE
        if nowy_status == StatusZamowieniaDoDostawcy.ANULOWANE
        else RodzajZdarzeniaHistorii.ZMIANA_STATUSU
    )
    historia_zmian_service.zapisz_wpis(
        db,
        TypDokumentuHistorii.ZAMOWIENIE_DO_DOSTAWCY,
        zamowienie.id,
        rodzaj,
        f"Zmieniono status zamówienia {zamowienie.numer} z '{stary_status.value}' "
        f"na '{nowy_status.value}'.",
    )
    db.commit()
    db.refresh(zamowienie)
    return zamowienie


def zbuduj_zamowienie_out(zamowienie: ZamowienieDoDostawcy) -> ZamowienieDoDostawcyOut:
    # Atrybut przejsciowy (nie mapowana kolumna) - bezpieczny do ustawienia na
    # instancji ORM, mirror app/services/oferty.py:zbuduj_oferte_out.
    zamowienie.dokument_wygenerowany_id = (
        zamowienie.dokumenty_wygenerowane[0].id
        if zamowienie.dokumenty_wygenerowane
        else None
    )
    return ZamowienieDoDostawcyOut.model_validate(zamowienie)
