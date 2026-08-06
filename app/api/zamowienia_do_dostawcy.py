from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import StatusZamowieniaDoDostawcy
from app.schemas.zamowienie_do_dostawcy import (
    ZamowienieDoDostawcyCreate,
    ZamowienieDoDostawcyOut,
    ZamowienieDoDostawcyStatusUpdate,
    ZamowienieDoDostawcyUpdate,
)
from app.schemas.wysylka_email import WyslijDokumentEmailIn, WyslijEmailOut
from app.services import pdf as pdf_service
from app.services import wysylka_email_dokumentow
from app.services import zamowienia_do_dostawcy as zamowienia_service

router = APIRouter(prefix="/zamowienia-do-dostawcy", tags=["zamowienia-do-dostawcy"])


@router.post("", response_model=ZamowienieDoDostawcyOut, status_code=201)
def utworz_zamowienie(dane: ZamowienieDoDostawcyCreate, db: Session = Depends(get_db)):
    zamowienie = zamowienia_service.utworz_zamowienie(db, dane)
    return zamowienia_service.zbuduj_zamowienie_out(zamowienie)


@router.get("", response_model=list[ZamowienieDoDostawcyOut])
def lista_zamowien(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    status: StatusZamowieniaDoDostawcy | None = Query(default=None),
    dostawca_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    zamowienia = zamowienia_service.lista_zamowien(db, skip, limit, status, dostawca_id)
    return [zamowienia_service.zbuduj_zamowienie_out(z) for z in zamowienia]


@router.get("/{zamowienie_id}", response_model=ZamowienieDoDostawcyOut)
def szczegoly_zamowienia(zamowienie_id: int, db: Session = Depends(get_db)):
    zamowienie = zamowienia_service.pobierz_zamowienie(db, zamowienie_id)
    return zamowienia_service.zbuduj_zamowienie_out(zamowienie)


@router.put("/{zamowienie_id}", response_model=ZamowienieDoDostawcyOut)
def edytuj_zamowienie(
    zamowienie_id: int, dane: ZamowienieDoDostawcyUpdate, db: Session = Depends(get_db)
):
    zamowienie = zamowienia_service.aktualizuj_zamowienie(db, zamowienie_id, dane)
    return zamowienia_service.zbuduj_zamowienie_out(zamowienie)


@router.patch("/{zamowienie_id}/status", response_model=ZamowienieDoDostawcyOut)
def zmien_status_zamowienia(
    zamowienie_id: int, dane: ZamowienieDoDostawcyStatusUpdate, db: Session = Depends(get_db)
):
    zamowienie = zamowienia_service.zmien_status_zamowienia(db, zamowienie_id, dane.status)
    return zamowienia_service.zbuduj_zamowienie_out(zamowienie)


@router.post("/{zamowienie_id}/email/wyslij", response_model=WyslijEmailOut)
def wyslij_zamowienie_email(
    zamowienie_id: int, dane: WyslijDokumentEmailIn, db: Session = Depends(get_db)
):
    return wysylka_email_dokumentow.wyslij_zamowienie_email(db, zamowienie_id, dane.adres_do)


@router.get("/{zamowienie_id}/pdf")
def pobierz_pdf_zamowienia(zamowienie_id: int, db: Session = Depends(get_db)):
    pdf_bytes, numer = pdf_service.generuj_pdf_zamowienia_do_dostawcy(db, zamowienie_id)
    nazwa_pliku = numer.replace("/", "_")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="zdd_{nazwa_pliku}.pdf"'
        },
    )
