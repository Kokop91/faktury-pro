from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.licznik_numeracji_zdd import LicznikNumeracjiZdd

PREFIKS_NUMERU_ZDD = "ZDD"


def nastepny_numer_zdd(db: Session, rok: int, miesiac: int) -> str:
    """Zwraca kolejny, ciagly numer zamowienia do dostawcy dla danego miesiaca
    i roku (np. ZDD/3/03/2026), reset co miesiac - mirror
    app/services/numeracja_ofert.py."""
    licznik = db.execute(
        select(LicznikNumeracjiZdd)
        .where(LicznikNumeracjiZdd.miesiac == miesiac, LicznikNumeracjiZdd.rok == rok)
        .with_for_update()
    ).scalar_one_or_none()

    if licznik is None:
        licznik = LicznikNumeracjiZdd(miesiac=miesiac, rok=rok, ostatni_numer=0)
        db.add(licznik)
        db.flush()

    licznik.ostatni_numer += 1
    db.flush()

    return f"{PREFIKS_NUMERU_ZDD}/{licznik.ostatni_numer}/{miesiac:02d}/{rok}"
