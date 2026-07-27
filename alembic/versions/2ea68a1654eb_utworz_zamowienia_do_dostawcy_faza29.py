"""utworz_zamowienia_do_dostawcy_faza29

Revision ID: 2ea68a1654eb
Revises: 8e92bb30b26d
Create Date: 2026-07-28 00:04:36.646701

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '2ea68a1654eb'
down_revision: Union[str, Sequence[str], None] = '8e92bb30b26d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'zamowienia_do_dostawcy',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('numer', sa.String(length=100), nullable=False),
        sa.Column('dostawca_id', sa.Integer(), nullable=False),
        sa.Column('data_wystawienia', sa.Date(), nullable=False),
        sa.Column('termin_realizacji', sa.Date(), nullable=False),
        sa.Column('waluta', sa.String(length=3), nullable=False),
        sa.Column('kurs_waluty', sa.Numeric(precision=12, scale=6), nullable=False),
        sa.Column('miejsce_dostawy', sa.String(length=500), nullable=True),
        sa.Column(
            'status',
            sa.Enum(
                'ROBOCZE', 'WYSLANE', 'ZREALIZOWANE', 'ANULOWANE',
                name='status_zamowienia_do_dostawcy',
            ),
            nullable=False,
        ),
        sa.Column('utworzono', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('zaktualizowano', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['dostawca_id'], ['klienci.id'], ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_zamowienia_do_dostawcy_numer'), 'zamowienia_do_dostawcy', ['numer'], unique=False,
    )

    op.create_table(
        'pozycje_zamowien_do_dostawcy',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('zamowienie_id', sa.Integer(), nullable=False),
        sa.Column('nazwa', sa.String(length=500), nullable=False),
        sa.Column('ilosc', sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column('jednostka_miary', sa.String(length=20), nullable=False),
        sa.Column('cena_netto_grosze', sa.BigInteger(), nullable=False),
        sa.Column(
            'stawka_vat',
            postgresql.ENUM(
                'STAWKA_23', 'STAWKA_8', 'STAWKA_5', 'STAWKA_0', 'ZW',
                name='stawka_vat', create_type=False,
            ),
            nullable=False,
        ),
        sa.Column('wartosc_netto_grosze', sa.BigInteger(), nullable=False),
        sa.Column('wartosc_vat_grosze', sa.BigInteger(), nullable=False),
        sa.Column('wartosc_brutto_grosze', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(['zamowienie_id'], ['zamowienia_do_dostawcy.id'], ),
        sa.PrimaryKeyConstraint('id'),
    )

    op.add_column(
        'dokumenty_magazynowe',
        sa.Column('zamowienie_zrodlowe_id', sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        'fk_dokumenty_magazynowe_zamowienie_zrodlowe_id_zamowienia',
        'dokumenty_magazynowe', 'zamowienia_do_dostawcy',
        ['zamowienie_zrodlowe_id'], ['id'],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        'fk_dokumenty_magazynowe_zamowienie_zrodlowe_id_zamowienia',
        'dokumenty_magazynowe', type_='foreignkey',
    )
    op.drop_column('dokumenty_magazynowe', 'zamowienie_zrodlowe_id')

    op.drop_table('pozycje_zamowien_do_dostawcy')

    op.drop_index(op.f('ix_zamowienia_do_dostawcy_numer'), table_name='zamowienia_do_dostawcy')
    op.drop_table('zamowienia_do_dostawcy')

    sa.Enum(name='status_zamowienia_do_dostawcy').drop(op.get_bind(), checkfirst=True)
