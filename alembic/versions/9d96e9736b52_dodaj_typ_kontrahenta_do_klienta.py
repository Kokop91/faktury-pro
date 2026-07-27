"""dodaj_typ_kontrahenta_do_klienta

Revision ID: 9d96e9736b52
Revises: c7a1f2b6e9d3
Create Date: 2026-07-27 23:46:40.935236

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9d96e9736b52'
down_revision: Union[str, Sequence[str], None] = 'c7a1f2b6e9d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Typ enuma trzeba utworzyc jawnie PRZED add_column (patrz 86543dc9edab -
    # add_column nie tworzy go automatycznie, w odroznieniu od create_table).
    typ_kontrahenta_typ = sa.Enum(
        'KLIENT', 'DOSTAWCA', 'OBA', name='typ_kontrahenta'
    )
    typ_kontrahenta_typ.create(op.get_bind(), checkfirst=True)

    # server_default='KLIENT' - dotyczy WYLACZNIE juz istniejacych wierszy,
    # zeby wszyscy dotychczasowi klienci zachowali dzisiejsze zachowanie
    # (widoczni wszedzie, gdzie appka dzis wybiera klienta).
    op.add_column(
        'klienci',
        sa.Column(
            'typ_kontrahenta',
            sa.Enum('KLIENT', 'DOSTAWCA', 'OBA', name='typ_kontrahenta', create_type=False),
            nullable=False,
            server_default='KLIENT',
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('klienci', 'typ_kontrahenta')
    sa.Enum(name='typ_kontrahenta').drop(op.get_bind(), checkfirst=True)
