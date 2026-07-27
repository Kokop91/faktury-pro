from sqlalchemy import Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class LicznikNumeracjiZdd(Base):
    """Licznik ostatniego uzytego numeru zamowienia do dostawcy (Faza 29) w
    danym miesiacu i roku - format ZDD/NUMER/MIESIAC/ROK, mirror
    LicznikNumeracjiOfert. Greenfield - zawsze liczony miesiecznie, bez
    problemu migracji z resetu rocznego (w odroznieniu od liczników
    faktur/ofert/dokumentow magazynowych, ktore istnialy juz wczesniej)."""

    __tablename__ = "liczniki_numeracji_zdd"
    __table_args__ = (
        UniqueConstraint("miesiac", "rok", name="uq_liczniki_numeracji_zdd_miesiac_rok"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    miesiac: Mapped[int] = mapped_column(Integer, nullable=False)
    rok: Mapped[int] = mapped_column(Integer, nullable=False)
    ostatni_numer: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
