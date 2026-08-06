"""dodaj_wyslanie_email_do_rodzaju_zdarzenia_historii_faza31

Dodaje nowa wartosc 'WYSLANIE_EMAIL' do JUZ UZYWANEGO enuma Postgresa
`rodzaj_zdarzenia_historii` (historia_zmian_service.zapisz_wpis loguje nia
wysylke dokumentu mailem, Faza 31). To PIERWSZE takie rozszerzenie w tym
repo - dotychczasowy jedyny precedens (9d96e9736b52) tworzyl zupelnie NOWY
typ enum dla nowej kolumny, nigdy nie dokladal wartosci do juz istniejacego.

WAZNA PULAPKA POSTGRESA: `ALTER TYPE ... ADD VALUE` w PostgreSQL 12+ NIE moze
biec w tej samej transakcji, w ktorej enum byl juz uzyty w zapytaniu - a
Alembic domyslnie owija KAZDA migracje w jedna transakcje. Ta migracja nie
robi nic innego w tym samym pliku, wiec bezpiecznym rozwiazaniem jest
uruchomienie ALTER TYPE we WLASNYM, automatycznie zatwierdzanym bloku
(`op.get_context().autocommit_block()`), poza normalna transakcja migracji -
to udokumentowany mechanizm Alembica dokladnie na ten przypadek.

`downgrade()` jest CELOWO no-opem: Postgres nie ma `ALTER TYPE ... DROP VALUE`.
Prawdziwe cofniecie wymagaloby przebudowy calego typu enum (nowy typ, migracja
kolumny, usuniecie starego typu) - poza zakresem, chyba ze faktycznie
potrzebne w przyszlosci.

Revision ID: efdcd77eecdb
Revises: 4300905d5b65
Create Date: 2026-08-06 00:05:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'efdcd77eecdb'
down_revision: Union[str, Sequence[str], None] = '4300905d5b65'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE rodzaj_zdarzenia_historii ADD VALUE 'WYSLANIE_EMAIL'")


def downgrade() -> None:
    # Celowy no-op - patrz docstring modulu.
    pass
