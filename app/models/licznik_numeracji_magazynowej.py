from sqlalchemy import Enum, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.enums import TypDokumentuMagazynowego


class LicznikNumeracjiMagazynowej(Base):
    """Licznik ostatniego uzytego numeru dokumentu magazynowego, osobny dla kazdego
    typu (PZ/WZ/PW/RW/MM), roku I MIESIACA (Faza 29 - reset miesieczny zamiast
    rocznego, zgodnie z realnym formatem uzywanym przez uzytkownika:
    TYP/NUMER/MIESIAC/ROK) - ciaglosc bez dziur w ramach typu+miesiaca+roku.
    """

    __tablename__ = "liczniki_numeracji_magazynowej"
    __table_args__ = (
        UniqueConstraint(
            "typ", "miesiac", "rok", name="uq_liczniki_numeracji_magazynowej_typ_miesiac_rok"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    typ: Mapped[TypDokumentuMagazynowego] = mapped_column(
        Enum(TypDokumentuMagazynowego, name="typ_dokumentu_magazynowego"),
        nullable=False,
    )
    # Nullable - dotyczy WYLACZNIE starych, sprzed Fazy 29 wierszy liczonych
    # rocznie (patrz migracja) - nowe wiersze zawsze dostaja realna wartosc
    # miesiaca, nigdy NULL.
    miesiac: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rok: Mapped[int] = mapped_column(Integer, nullable=False)
    ostatni_numer: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
