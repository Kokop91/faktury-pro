"""dodaj_szablon_wysylki_dokumentu_faza31

Dwie nowe, opcjonalne kolumny na Firma dla wspolnego szablonu wysylki
dokumentu mailem (faktura/oferta/dokument magazynowy/ZDD) - czysto
schematowa migracja, mirror 88afe040a007 (dodanie pol Firma bez transformacji
danych - None = uzyj wbudowanego domyslnego szablonu).

Revision ID: 4300905d5b65
Revises: b3bc7e8b6e79
Create Date: 2026-08-06 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4300905d5b65'
down_revision: Union[str, Sequence[str], None] = 'b3bc7e8b6e79'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'firmy', sa.Column('wysylka_dokumentu_szablon_temat', sa.String(length=255), nullable=True)
    )
    op.add_column(
        'firmy', sa.Column('wysylka_dokumentu_szablon_tresc', sa.Text(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column('firmy', 'wysylka_dokumentu_szablon_tresc')
    op.drop_column('firmy', 'wysylka_dokumentu_szablon_temat')
