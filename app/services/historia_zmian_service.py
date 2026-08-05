"""Audyt zmian dokumentow (Faza 30).

Wystawia WYLACZNIE `zapisz_wpis`/`lista_historii` - to egzekwuje regule z
docstringu `app.models.historia_zmian.HistoriaZmian`, ze wpisy sa nieusuwalne
i nieedytowalne z poziomu aplikacji. NIGDY nie dodawaj `usun_wpis` ani
`aktualizuj_wpis` do tego modulu.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Firma, HistoriaZmian
from app.models.enums import RodzajZdarzeniaHistorii, TypDokumentuHistorii


def _pobierz_wykonawce(db: Session) -> str | None:
    """Best-effort odczyt Firma.przygotowal - NIGDY nie rzuca, w odroznieniu
    od `firma_service.pobierz_firme`. Zapisanie wpisu historii nie moze
    przerwac glownej mutacji biznesowej tylko dlatego, ze dane firmy nie sa
    jeszcze skonfigurowane (albo sa zdublowane)."""
    firma = db.execute(select(Firma)).scalars().first()
    return firma.przygotowal if firma is not None else None


def zapisz_wpis(
    db: Session,
    typ_dokumentu: TypDokumentuHistorii,
    dokument_id: int,
    rodzaj_zdarzenia: RodzajZdarzeniaHistorii,
    opis: str,
) -> HistoriaZmian:
    """Dodaje wpis historii do sesji (`db.add`) BEZ wlasnego flush/commit -
    kazde miejsce wywolania i tak commituje wlasna mutacje (albo, przy
    `commit=False` w warstwie magazynowej, robi to funkcja wywolujaca wyzej
    w lancuchu), wiec wpis historii zawsze jedzie na tym samym commicie."""
    wpis = HistoriaZmian(
        typ_dokumentu=typ_dokumentu,
        dokument_id=dokument_id,
        rodzaj_zdarzenia=rodzaj_zdarzenia,
        opis=opis,
        wykonawca=_pobierz_wykonawce(db),
    )
    db.add(wpis)
    return wpis


def lista_historii(
    db: Session,
    typ_dokumentu: TypDokumentuHistorii,
    dokument_id: int,
) -> list[HistoriaZmian]:
    return list(
        db.execute(
            select(HistoriaZmian)
            .where(
                HistoriaZmian.typ_dokumentu == typ_dokumentu,
                HistoriaZmian.dokument_id == dokument_id,
            )
            .order_by(HistoriaZmian.utworzono.desc(), HistoriaZmian.id.desc())
        )
        .scalars()
        .all()
    )
