from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.wyszukiwanie import WynikWyszukiwaniaOut
from app.services import wyszukiwanie as wyszukiwanie_service

router = APIRouter(prefix="/wyszukiwanie", tags=["wyszukiwanie"])


@router.get("", response_model=WynikWyszukiwaniaOut)
def wyszukaj(fraza: str = Query(...), db: Session = Depends(get_db)):
    return wyszukiwanie_service.wyszukaj(db, fraza)
