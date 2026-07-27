"""dodaj_pola_dokument_magazynowy_i_oferta_faza29

Revision ID: 1a81bcbd7b65
Revises: 88afe040a007
Create Date: 2026-07-27 23:52:42.155698

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1a81bcbd7b65'
down_revision: Union[str, Sequence[str], None] = '88afe040a007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'dokumenty_magazynowe',
        sa.Column('kontrahent_id', sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        'fk_dokumenty_magazynowe_kontrahent_id_klienci',
        'dokumenty_magazynowe', 'klienci',
        ['kontrahent_id'], ['id'],
    )
    op.add_column('dokumenty_magazynowe', sa.Column('budowa', sa.String(length=255), nullable=True))
    op.add_column('dokumenty_magazynowe', sa.Column('uwagi', sa.Text(), nullable=True))

    op.add_column('oferty', sa.Column('budowa', sa.String(length=255), nullable=True))
    op.add_column('oferty', sa.Column('warunki_handlowe', sa.Text(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('oferty', 'warunki_handlowe')
    op.drop_column('oferty', 'budowa')

    op.drop_column('dokumenty_magazynowe', 'uwagi')
    op.drop_column('dokumenty_magazynowe', 'budowa')
    op.drop_constraint(
        'fk_dokumenty_magazynowe_kontrahent_id_klienci',
        'dokumenty_magazynowe', type_='foreignkey',
    )
    op.drop_column('dokumenty_magazynowe', 'kontrahent_id')
