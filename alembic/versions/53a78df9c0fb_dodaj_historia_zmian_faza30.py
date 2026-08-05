"""dodaj_historia_zmian_faza30

Revision ID: 53a78df9c0fb
Revises: 2ea68a1654eb
Create Date: 2026-08-05 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '53a78df9c0fb'
down_revision: Union[str, Sequence[str], None] = '2ea68a1654eb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'historia_zmian',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column(
            'typ_dokumentu',
            sa.Enum(
                'FAKTURA', 'DOKUMENT_MAGAZYNOWY', 'OFERTA',
                'ZAMOWIENIE_DO_DOSTAWCY', 'INWENTARYZACJA',
                name='typ_dokumentu_historii',
            ),
            nullable=False,
        ),
        sa.Column('dokument_id', sa.Integer(), nullable=False),
        sa.Column(
            'rodzaj_zdarzenia',
            sa.Enum(
                'UTWORZENIE', 'EDYCJA', 'ZMIANA_STATUSU', 'ZATWIERDZENIE', 'ANULOWANIE',
                name='rodzaj_zdarzenia_historii',
            ),
            nullable=False,
        ),
        sa.Column('opis', sa.Text(), nullable=False),
        sa.Column('wykonawca', sa.String(length=255), nullable=True),
        sa.Column('utworzono', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_historia_zmian_typ_dokumentu'), 'historia_zmian', ['typ_dokumentu'], unique=False,
    )
    op.create_index(
        op.f('ix_historia_zmian_dokument_id'), 'historia_zmian', ['dokument_id'], unique=False,
    )
    op.create_index(
        op.f('ix_historia_zmian_utworzono'), 'historia_zmian', ['utworzono'], unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_historia_zmian_utworzono'), table_name='historia_zmian')
    op.drop_index(op.f('ix_historia_zmian_dokument_id'), table_name='historia_zmian')
    op.drop_index(op.f('ix_historia_zmian_typ_dokumentu'), table_name='historia_zmian')
    op.drop_table('historia_zmian')

    sa.Enum(name='rodzaj_zdarzenia_historii').drop(op.get_bind(), checkfirst=True)
    sa.Enum(name='typ_dokumentu_historii').drop(op.get_bind(), checkfirst=True)
