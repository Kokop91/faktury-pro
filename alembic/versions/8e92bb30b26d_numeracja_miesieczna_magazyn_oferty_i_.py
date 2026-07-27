"""numeracja_miesieczna_magazyn_oferty_i_zdd_faza29

Revision ID: 8e92bb30b26d
Revises: 1a81bcbd7b65
Create Date: 2026-07-28 00:00:21.526050

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8e92bb30b26d'
down_revision: Union[str, Sequence[str], None] = '1a81bcbd7b65'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Reset miesieczny zamiast rocznego (Faza 29) - stare liczniki (rok-only)
    # zostaja w bazie nietkniete jako martwe dane (kolumna miesiac=NULL dla
    # nich), nowe wpisy zawsze dostaja realny miesiac. Numery juz zapisane na
    # wystawionych dokumentach (kolumna 'numer', zwykly tekst) sa calkowicie
    # niezalezne od licznika i pozostaja bez zmian.
    op.drop_constraint(
        'uq_liczniki_numeracji_magazynowej_typ_rok',
        'liczniki_numeracji_magazynowej', type_='unique',
    )
    op.add_column(
        'liczniki_numeracji_magazynowej',
        sa.Column('miesiac', sa.Integer(), nullable=True),
    )
    op.create_unique_constraint(
        'uq_liczniki_numeracji_magazynowej_typ_miesiac_rok',
        'liczniki_numeracji_magazynowej', ['typ', 'miesiac', 'rok'],
    )

    op.drop_constraint(
        'uq_liczniki_numeracji_ofert_rok',
        'liczniki_numeracji_ofert', type_='unique',
    )
    op.add_column(
        'liczniki_numeracji_ofert',
        sa.Column('miesiac', sa.Integer(), nullable=True),
    )
    op.create_unique_constraint(
        'uq_liczniki_numeracji_ofert_miesiac_rok',
        'liczniki_numeracji_ofert', ['miesiac', 'rok'],
    )

    op.create_table(
        'liczniki_numeracji_zdd',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('miesiac', sa.Integer(), nullable=False),
        sa.Column('rok', sa.Integer(), nullable=False),
        sa.Column('ostatni_numer', sa.Integer(), nullable=False),
        sa.UniqueConstraint('miesiac', 'rok', name='uq_liczniki_numeracji_zdd_miesiac_rok'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('liczniki_numeracji_zdd')

    op.drop_constraint(
        'uq_liczniki_numeracji_ofert_miesiac_rok',
        'liczniki_numeracji_ofert', type_='unique',
    )
    op.drop_column('liczniki_numeracji_ofert', 'miesiac')
    op.create_unique_constraint(
        'uq_liczniki_numeracji_ofert_rok', 'liczniki_numeracji_ofert', ['rok'],
    )

    op.drop_constraint(
        'uq_liczniki_numeracji_magazynowej_typ_miesiac_rok',
        'liczniki_numeracji_magazynowej', type_='unique',
    )
    op.drop_column('liczniki_numeracji_magazynowej', 'miesiac')
    op.create_unique_constraint(
        'uq_liczniki_numeracji_magazynowej_typ_rok',
        'liczniki_numeracji_magazynowej', ['typ', 'rok'],
    )
