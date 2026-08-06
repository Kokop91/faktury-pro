from datetime import datetime

from sqlalchemy import Boolean, Enum, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base
from app.models.enums import TypKontrahenta


class Klient(Base):
    __tablename__ = "klienci"

    id: Mapped[int] = mapped_column(primary_key=True)
    firma_id: Mapped[int] = mapped_column(ForeignKey("firmy.id"), nullable=False)

    nazwa: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    nip: Mapped[str | None] = mapped_column(String(10))

    ulica: Mapped[str | None] = mapped_column(String(255))
    kod_pocztowy: Mapped[str | None] = mapped_column(String(10))
    miejscowosc: Mapped[str | None] = mapped_column(String(255))
    kraj: Mapped[str] = mapped_column(String(100), nullable=False, default="Polska")

    email: Mapped[str | None] = mapped_column(String(255))
    telefon: Mapped[str | None] = mapped_column(String(30))

    domyslna_waluta: Mapped[str] = mapped_column(String(3), nullable=False, default="PLN")
    domyslny_termin_platnosci_dni: Mapped[int] = mapped_column(
        Integer, nullable=False, default=14
    )

    aktywny: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Faza 29 - rola kontrahenta (klient/dostawca/oba), patrz app/models/enums.py:
    # TypKontrahenta. Domyslnie KLIENT (server_default), zeby wszystkie
    # istniejace wiersze sprzed tej kolumny zachowaly dotychczasowe zachowanie
    # (widoczne wszedzie tam, gdzie appka dzis wybiera klienta).
    typ_kontrahenta: Mapped[TypKontrahenta] = mapped_column(
        Enum(TypKontrahenta, name="typ_kontrahenta"),
        nullable=False,
        default=TypKontrahenta.KLIENT,
        server_default=TypKontrahenta.KLIENT.name,
    )

    utworzono: Mapped[datetime] = mapped_column(server_default=func.now())
    zaktualizowano: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )

    firma: Mapped["Firma"] = relationship(back_populates="klienci")
    faktury: Mapped[list["Faktura"]] = relationship(back_populates="klient")
    oferty: Mapped[list["Oferta"]] = relationship(back_populates="klient")
