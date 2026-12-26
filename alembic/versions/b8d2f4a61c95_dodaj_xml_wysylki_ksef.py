"""dodaj_xml_wysylki_ksef

Dokladne bajty XML FA(3) faktury przekazanej do KSeF - ze skrotu tych bajtow
powstaje kod QR na wydruku. Istniejace faktury zostaja z NULL: XML-a nie da sie
odtworzyc (DataWytworzeniaFa), przyjete mozna pobrac z KSeF.

Revision ID: b8d2f4a61c95
Revises: a4e1c9b7d230
Create Date: 2026-12-26 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b8d2f4a61c95'
down_revision: Union[str, Sequence[str], None] = 'a4e1c9b7d230'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('faktury', sa.Column('ksef_xml', sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    op.drop_column('faktury', 'ksef_xml')
