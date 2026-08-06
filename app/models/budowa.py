from datetime import date, datetime

from sqlalchemy import Date, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base
from app.models.enums import StatusBudowy


class Budowa(Base):
    """Budowa (plac budowy/projekt, Faza 31) - do tej fazy istniala wylacznie
    jako wolny tekst na WZ/Oferta (patrz migracja przenoszaca istniejace
    wartosci na wiersze tej tabeli). Wlasny, standalone obiekt (nie wariant
    Klienta) - budowa nie jest kontrahentem, nie ma NIP/adresu rozliczeniowego."""

    __tablename__ = "budowy"

    id: Mapped[int] = mapped_column(primary_key=True)
    firma_id: Mapped[int] = mapped_column(ForeignKey("firmy.id"), nullable=False)

    nazwa: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    adres: Mapped[str | None] = mapped_column(String(255))
    opis: Mapped[str | None] = mapped_column(Text)
    status: Mapped[StatusBudowy] = mapped_column(
        Enum(StatusBudowy, name="status_budowy"),
        nullable=False,
        default=StatusBudowy.AKTYWNA,
        server_default=StatusBudowy.AKTYWNA.name,
    )
    data_rozpoczecia: Mapped[date | None] = mapped_column(Date)

    utworzono: Mapped[datetime] = mapped_column(server_default=func.now())
    zaktualizowano: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )

    firma: Mapped["Firma"] = relationship(back_populates="budowy")
