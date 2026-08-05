from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import TypDokumentuHistorii
from app.schemas.historia_zmian import HistoriaZmianOut
from app.services import historia_zmian_service

router = APIRouter(prefix="/historia-zmian", tags=["historia-zmian"])


@router.get("", response_model=list[HistoriaZmianOut])
def lista_historii(
    typ_dokumentu: TypDokumentuHistorii = Query(...),
    dokument_id: int = Query(...),
    db: Session = Depends(get_db),
):
    return historia_zmian_service.lista_historii(db, typ_dokumentu, dokument_id)
