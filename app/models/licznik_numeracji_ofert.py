from sqlalchemy import Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class LicznikNumeracjiOfert(Base):
    """Licznik ostatniego uzytego numeru oferty w danym miesiacu i roku (Faza 29 -
    reset miesieczny zamiast rocznego, format OF/NUMER/MIESIAC/ROK) - ciaglosc
    bez dziur w ramach miesiaca+roku."""

    __tablename__ = "liczniki_numeracji_ofert"
    __table_args__ = (
        UniqueConstraint("miesiac", "rok", name="uq_liczniki_numeracji_ofert_miesiac_rok"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Nullable - patrz komentarz w LicznikNumeracjiMagazynowej (stare, sprzed
    # Fazy 29 wiersze liczone rocznie).
    miesiac: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rok: Mapped[int] = mapped_column(Integer, nullable=False)
    ostatni_numer: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
