from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.budowa import BudowaCreate, BudowaOut, BudowaPodsumowanieOut, BudowaUpdate
from app.services import budowy as budowy_service

router = APIRouter(prefix="/budowy", tags=["budowy"])


@router.post("", response_model=BudowaOut, status_code=201)
def dodaj_budowe(dane: BudowaCreate, db: Session = Depends(get_db)):
    return budowy_service.utworz_budowe(db, dane)


@router.get("", response_model=list[BudowaOut])
def lista_budow(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    tylko_aktywne: bool = Query(default=True),
    fraza: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    return budowy_service.lista_budow(db, skip, limit, tylko_aktywne, fraza)


@router.get("/{budowa_id}", response_model=BudowaOut)
def szczegoly_budowy(budowa_id: int, db: Session = Depends(get_db)):
    return budowy_service.pobierz_budowe(db, budowa_id)


@router.get("/{budowa_id}/podsumowanie", response_model=BudowaPodsumowanieOut)
def podsumowanie_budowy(budowa_id: int, db: Session = Depends(get_db)):
    return budowy_service.podsumowanie_budowy(db, budowa_id)


@router.put("/{budowa_id}", response_model=BudowaOut)
def edytuj_budowe(budowa_id: int, dane: BudowaUpdate, db: Session = Depends(get_db)):
    return budowy_service.aktualizuj_budowe(db, budowa_id, dane)


@router.delete("/{budowa_id}", status_code=204)
def usun_budowe(budowa_id: int, db: Session = Depends(get_db)):
    budowy_service.usun_budowe(db, budowa_id)
