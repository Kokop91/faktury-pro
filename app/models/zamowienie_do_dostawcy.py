from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Date, Enum, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base
from app.models.enums import StatusZamowieniaDoDostawcy, StawkaVat


class ZamowienieDoDostawcy(Base):
    """ZDD - Zamowienie do dostawcy (Faza 29), mirror struktury Oferta (Faza 24).
    NIE zmienia stanu magazynowego samo w sobie (Model B, patrz CLAUDE.md) -
    dopiero PZ wygenerowane z niego (przez GUI-review, mirror formularz_wz_z_faktury.py
    z Fazy 19) faktycznie przyjmuje towar na stan, patrz
    DokumentMagazynowy.zamowienie_zrodlowe_id."""

    __tablename__ = "zamowienia_do_dostawcy"

    id: Mapped[int] = mapped_column(primary_key=True)

    numer: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    dostawca_id: Mapped[int] = mapped_column(ForeignKey("klienci.id"), nullable=False)

    data_wystawienia: Mapped[date] = mapped_column(Date, nullable=False)
    termin_realizacji: Mapped[date] = mapped_column(Date, nullable=False)

    waluta: Mapped[str] = mapped_column(String(3), nullable=False, default="PLN")
    kurs_waluty: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("1")
    )
    miejsce_dostawy: Mapped[str | None] = mapped_column(String(500), nullable=True)

    status: Mapped[StatusZamowieniaDoDostawcy] = mapped_column(
        Enum(StatusZamowieniaDoDostawcy, name="status_zamowienia_do_dostawcy"),
        nullable=False,
        default=StatusZamowieniaDoDostawcy.ROBOCZE,
    )

    utworzono: Mapped[datetime] = mapped_column(server_default=func.now())
    zaktualizowano: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )

    dostawca: Mapped["Klient"] = relationship()
    pozycje: Mapped[list["PozycjaZamowieniaDoDostawcy"]] = relationship(
        back_populates="zamowienie", cascade="all, delete-orphan"
    )
    dokumenty_wygenerowane: Mapped[list["DokumentMagazynowy"]] = relationship(
        back_populates="zamowienie_zrodlowe"
    )

    @property
    def suma_netto_grosze(self) -> int:
        return sum(pozycja.wartosc_netto_grosze for pozycja in self.pozycje)

    @property
    def suma_vat_grosze(self) -> int:
        return sum(pozycja.wartosc_vat_grosze for pozycja in self.pozycje)

    @property
    def suma_brutto_grosze(self) -> int:
        return sum(pozycja.wartosc_brutto_grosze for pozycja in self.pozycje)


class PozycjaZamowieniaDoDostawcy(Base):
    __tablename__ = "pozycje_zamowien_do_dostawcy"

    id: Mapped[int] = mapped_column(primary_key=True)
    zamowienie_id: Mapped[int] = mapped_column(
        ForeignKey("zamowienia_do_dostawcy.id"), nullable=False
    )

    nazwa: Mapped[str] = mapped_column(String(500), nullable=False)
    ilosc: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    jednostka_miary: Mapped[str] = mapped_column(String(20), nullable=False)

    cena_netto_grosze: Mapped[int] = mapped_column(BigInteger, nullable=False)
    stawka_vat: Mapped[StawkaVat] = mapped_column(
        Enum(StawkaVat, name="stawka_vat"), nullable=False
    )

    wartosc_netto_grosze: Mapped[int] = mapped_column(BigInteger, nullable=False)
    wartosc_vat_grosze: Mapped[int] = mapped_column(BigInteger, nullable=False)
    wartosc_brutto_grosze: Mapped[int] = mapped_column(BigInteger, nullable=False)

    zamowienie: Mapped["ZamowienieDoDostawcy"] = relationship(back_populates="pozycje")
