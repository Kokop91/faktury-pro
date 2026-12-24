"""dodaj_srodowisko_ksef_do_faktury

Srodowisko KSeF ('testowe'/'produkcyjne'), do ktorego szla ostatnia wysylka
faktury - sprawdzanie statusu i pobieranie UPO pyta tylko o to srodowisko.

Istniejace wiersze zostaja z NULL (nieznane): biezace ustawienie moglo sie
zmienic od czasu wysylki, wiec nie ma z czego uzupelnic tej wartosci.

Revision ID: a4e1c9b7d230
Revises: efdcd77eecdb
Create Date: 2026-12-24 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a4e1c9b7d230'
down_revision: Union[str, Sequence[str], None] = 'efdcd77eecdb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('faktury', sa.Column('ksef_srodowisko', sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column('faktury', 'ksef_srodowisko')
