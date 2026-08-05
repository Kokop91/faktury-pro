from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import RodzajZdarzeniaHistorii, TypDokumentuHistorii


class HistoriaZmianOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    typ_dokumentu: TypDokumentuHistorii
    dokument_id: int
    rodzaj_zdarzenia: RodzajZdarzeniaHistorii
    opis: str
    wykonawca: str | None
    utworzono: datetime
