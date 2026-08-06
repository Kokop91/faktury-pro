"""dodaj_indeks_klienci_nazwa

`klienci.nazwa` swiadomie pominiete w poprzedniej migracji wydajnosciowej
(7f5a554bf78f) - w tamtym momencie nic nie odpytywalo bazy po tej kolumnie
(wyszukiwanie klienta bylo wylacznie po stronie GUI). Teraz potrzebne dla
nowej globalnej wyszukiwarki (Faza 31/32, app/services/wyszukiwanie.py),
ktora robi `Klient.nazwa.ilike(...)`.

Revision ID: b3bc7e8b6e79
Revises: c2235dcc7918
Create Date: 2026-08-05 00:05:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'b3bc7e8b6e79'
down_revision: Union[str, Sequence[str], None] = 'c2235dcc7918'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(op.f('ix_klienci_nazwa'), 'klienci', ['nazwa'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_klienci_nazwa'), table_name='klienci')
