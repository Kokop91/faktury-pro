"""dodaj_pola_firma_magazyn_produkt_faza29

Revision ID: 88afe040a007
Revises: 9d96e9736b52
Create Date: 2026-07-27 23:52:40.878890

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '88afe040a007'
down_revision: Union[str, Sequence[str], None] = '9d96e9736b52'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('firmy', sa.Column('przygotowal', sa.String(length=255), nullable=True))
    op.add_column('firmy', sa.Column('strona_www', sa.String(length=255), nullable=True))
    op.add_column('firmy', sa.Column('domyslne_warunki_handlowe', sa.Text(), nullable=True))

    op.add_column('magazyny', sa.Column('kod', sa.String(length=20), nullable=True))

    op.add_column('produkty', sa.Column('kod_pkwiu_cn', sa.String(length=50), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('produkty', 'kod_pkwiu_cn')
    op.drop_column('magazyny', 'kod')
    op.drop_column('firmy', 'domyslne_warunki_handlowe')
    op.drop_column('firmy', 'strona_www')
    op.drop_column('firmy', 'przygotowal')
