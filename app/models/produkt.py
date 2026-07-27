from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base
from app.models.enums import StawkaVat


class Produkt(Base):
    __tablename__ = "produkty"

    id: Mapped[int] = mapped_column(primary_key=True)
    firma_id: Mapped[int] = mapped_column(ForeignKey("firmy.id"), nullable=False)

    nazwa: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    jednostka_miary: Mapped[str] = mapped_column(String(20), nullable=False)
    cena_netto_grosze: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # Faza 29 - opcjonalny kod PKWiU/CN, drukowany przed nazwa towaru na
    # dokumentach magazynowych/handlowych w formacie "(PKWiU/CN:{kod}){nazwa}".
    kod_pkwiu_cn: Mapped[str | None] = mapped_column(String(50))
    # Faza 25 - koszt zakupu/wytworzenia jednostkowy, OPCJONALNY (appka nie zna
    # go automatycznie znikad). Produkty bez tej wartosci sa pomijane w
    # rentownosc_service.rentownosc_produktow, nigdy traktowane jako koszt=0.
    koszt_zakupu_grosze: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    domyslna_stawka_vat: Mapped[StawkaVat] = mapped_column(
        Enum(StawkaVat, name="stawka_vat"),
        nullable=False,
        default=StawkaVat.STAWKA_23,
    )

    # Towar magazynowy (ma stan, przechodzi przez dokumenty magazynowe) vs usluga
    # (bez stanu) - patrz CLAUDE.md, regula 5. Uslugi nigdy nie maja wierszy
    # w stany_magazynowe ani pozycji w dokumentach magazynowych.
    jest_magazynowy: Mapped[bool] = mapped_column(Boolean, nullable=False)

    # Faza 21 (split payment) - swiadomy wybor uzytkownika przy tworzeniu
    # produktu: appka nie moze sama wiedziec, ze dany towar/usluga jest
    # "wyrobem stalowym" czy inna pozycja z zalacznika nr 15 do ustawy o VAT
    # bez informacji od czlowieka. Uzywane do automatycznego wykrywania
    # obowiazku MPP na fakturze (app/services/mpp_service.py) przez
    # dopasowanie PozycjaFaktury.nazwa po tekscie (ten sam wzorzec co
    # dopasowanie WZ z Fazy 19 - PozycjaFaktury nie ma FK do Produkt).
    objety_zalacznikiem_15: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )

    aktywny: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    utworzono: Mapped[datetime] = mapped_column(server_default=func.now())
    zaktualizowano: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )

    firma: Mapped["Firma"] = relationship(back_populates="produkty")
    stany_magazynowe: Mapped[list["StanMagazynowy"]] = relationship(
        back_populates="produkt"
    )

    @property
    def nazwa_z_kodem(self) -> str:
        """Nazwa poprzedzona kodem PKWiU/CN (Faza 29), do wydruku na
        dokumentach magazynowych/handlowych - patrz app/services/pdf.py."""
        if self.kod_pkwiu_cn:
            return f"(PKWiU/CN:{self.kod_pkwiu_cn}){self.nazwa}"
        return self.nazwa
