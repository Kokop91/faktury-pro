from datetime import datetime

from sqlalchemy import Enum, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base
from app.models.enums import RodzajZdarzeniaHistorii, TypDokumentuHistorii


class HistoriaZmian(Base):
    """Audyt zmian dokumentow - kazdy wiersz to JEDNO zdarzenie (utworzenie/
    edycja/zmiana statusu/zatwierdzenie/anulowanie) na jednym dokumencie
    dowolnego typu (Faktura/DokumentMagazynowy/Oferta/ZamowienieDoDostawcy/
    Inwentaryzacja - rozroznione przez typ_dokumentu+dokument_id, bez FK do
    konkretnej tabeli, bo appka nie ma jednej wspolnej tabeli dokumentow).

    `opis` to GOTOWY, czytelny tekst po polsku zbudowany w warstwie serwisowej
    w momencie zdarzenia (nie surowy JSON pol) - tylko serwis zna kontekst
    potrzebny do sformulowania czytelnego zdania (nazwy produktow, etykiety
    pol), wiec formatowanie ma sens wylacznie tam, nie przy odczycie w GUI.

    `wykonawca` to Firma.przygotowal w chwili zdarzenia (jesli ustawione) -
    appka jest jednostanowiskowa (jedno haslo per profil, brak systemu wielu
    uzytkownikow), wiec to jedyne dostepne, ograniczone zrodlo "kto" - pole
    tekstowe wpisane w Ustawieniach, NIE prawdziwa tozsamosc aktora. None,
    gdy pole nie jest ustawione (nie zgadujemy).

    Wpisy sa NIEUSUWALNE i nieedytowalne Z POZIOMU APLIKACJI - egzekwowane
    przez nieobecnosc jakiejkolwiek funkcji serwisowej/endpointu do
    usuniecia/edycji (patrz app/services/historia_zmian_service.py -
    wystawia wylacznie zapisz_wpis/lista_historii).
    """

    __tablename__ = "historia_zmian"

    id: Mapped[int] = mapped_column(primary_key=True)

    typ_dokumentu: Mapped[TypDokumentuHistorii] = mapped_column(
        Enum(TypDokumentuHistorii, name="typ_dokumentu_historii"),
        nullable=False,
        index=True,
    )
    dokument_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    rodzaj_zdarzenia: Mapped[RodzajZdarzeniaHistorii] = mapped_column(
        Enum(RodzajZdarzeniaHistorii, name="rodzaj_zdarzenia_historii"),
        nullable=False,
    )
    opis: Mapped[str] = mapped_column(Text, nullable=False)
    wykonawca: Mapped[str | None] = mapped_column(String(255))

    utworzono: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
