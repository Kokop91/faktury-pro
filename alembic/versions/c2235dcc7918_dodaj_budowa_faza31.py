"""dodaj_budowa_faza31

Pierwsza migracja w tym repozytorium, ktora realnie PRZEKSZTALCA dane
istniejacych wierszy, nie tylko dodaje kolumne (wszystkie 24 wczesniejsze
migracje sa czysto schematowe - `server_default` uzywany dotad byl zawsze
stala wartoscia, nigdy backfillem per-wiersz).

"Budowa" istniala dotad jako wolny tekst na `dokumenty_magazynowe.budowa`
(tylko WZ) i `oferty.budowa`. Ta migracja:
1. Tworzy tabele `budowy` (wlasny, standalone obiekt - NIE wariant Klienta).
2. Dodaje `budowa_id` (FK) na obu tabelach.
3. Dla kazdej NIEPUSTEJ (po `trim()`) wartosci tekstowej `budowa` w obu
   tabelach tworzy DOKLADNIE JEDEN wiersz w `budowy` per unikalna,
   PRZYCIETA (trim) wartosc - dopasowanie po trim, BEZ ujednolicania
   wielkosci liter (decyzja swiadoma: "Osiedle Słoneczne" i
   "osiedle słoneczne" to dwie ROZNE budowy, nie scalamy ich automatycznie -
   ryzyko polaczenia dwoch faktycznie roznych placow budowy jest gorsze niz
   pozostawienie osobnych wierszy do recznego scalenia przez uzytkownika).
4. Podpina `budowa_id` na obu tabelach po dopasowaniu tekstu.
5. Usuwa stare kolumny tekstowe `budowa` (nie zostawiamy martwego,
   rozjezdzajacego sie bliznieaka FK).

WAZNE dla osoby uruchamiajacej te migracje na prawdziwych danych: po
migracji NALEZY recznie przejrzec tabele `budowy` pod katem bliskich
duplikatow, ktorych samo `trim()` nie wykryje (rozne znaki diakrytyczne,
"ul. Kwiatowa 5" vs "Kwiatowa 5" itp.) - zobacz CHECKLIST_WYDANIA.md /
sekcje weryfikacji tej fazy w PLAN_PROJEKTU.md.

Revision ID: c2235dcc7918
Revises: 53a78df9c0fb
Create Date: 2026-08-05 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c2235dcc7918'
down_revision: Union[str, Sequence[str], None] = '53a78df9c0fb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'budowy',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('firma_id', sa.Integer(), nullable=False),
        sa.Column('nazwa', sa.String(length=255), nullable=False),
        sa.Column('adres', sa.String(length=255), nullable=True),
        sa.Column('opis', sa.Text(), nullable=True),
        sa.Column(
            'status',
            sa.Enum('AKTYWNA', 'ZAKONCZONA', name='status_budowy'),
            nullable=False,
            server_default='AKTYWNA',
        ),
        sa.Column('data_rozpoczecia', sa.Date(), nullable=True),
        sa.Column('utworzono', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('zaktualizowano', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['firma_id'], ['firmy.id'], ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_budowy_nazwa'), 'budowy', ['nazwa'], unique=False)

    op.add_column('dokumenty_magazynowe', sa.Column('budowa_id', sa.Integer(), nullable=True))
    op.add_column('oferty', sa.Column('budowa_id', sa.Integer(), nullable=True))

    # --- Backfill: tekst wolny -> wiersze budowy, dopasowane po trim() ---
    op.execute(sa.text(
        """
        INSERT INTO budowy (firma_id, nazwa, status, utworzono, zaktualizowano)
        SELECT (SELECT id FROM firmy LIMIT 1), zrodlo.nazwa, 'AKTYWNA', now(), now()
        FROM (
            SELECT DISTINCT trim(budowa) AS nazwa
            FROM dokumenty_magazynowe
            WHERE budowa IS NOT NULL AND trim(budowa) != ''
            UNION
            SELECT DISTINCT trim(budowa) AS nazwa
            FROM oferty
            WHERE budowa IS NOT NULL AND trim(budowa) != ''
        ) AS zrodlo
        WHERE EXISTS (SELECT 1 FROM firmy)
        """
    ))
    op.execute(sa.text(
        """
        UPDATE dokumenty_magazynowe
        SET budowa_id = budowy.id
        FROM budowy
        WHERE budowy.nazwa = trim(dokumenty_magazynowe.budowa)
          AND dokumenty_magazynowe.budowa IS NOT NULL
          AND trim(dokumenty_magazynowe.budowa) != ''
        """
    ))
    op.execute(sa.text(
        """
        UPDATE oferty
        SET budowa_id = budowy.id
        FROM budowy
        WHERE budowy.nazwa = trim(oferty.budowa)
          AND oferty.budowa IS NOT NULL
          AND trim(oferty.budowa) != ''
        """
    ))

    op.create_foreign_key(
        'fk_dokumenty_magazynowe_budowa_id_budowy',
        'dokumenty_magazynowe', 'budowy', ['budowa_id'], ['id'],
    )
    op.create_foreign_key(
        'fk_oferty_budowa_id_budowy',
        'oferty', 'budowy', ['budowa_id'], ['id'],
    )

    op.drop_column('dokumenty_magazynowe', 'budowa')
    op.drop_column('oferty', 'budowa')


def downgrade() -> None:
    """Downgrade schema. Odtwarza kolumny tekstowe z Budowa.nazwa przez
    budowa_id - stratne WYLACZNIE dla wierszy budowy utworzonych PO tej
    migracji bez zadnego powiazanego dokumentu (znikaja razem z tabela,
    nieszkodliwe - nie mialy zadnego tekstu do odtworzenia)."""
    op.add_column('oferty', sa.Column('budowa', sa.String(length=255), nullable=True))
    op.add_column('dokumenty_magazynowe', sa.Column('budowa', sa.String(length=255), nullable=True))

    op.execute(sa.text(
        """
        UPDATE oferty SET budowa = budowy.nazwa
        FROM budowy WHERE budowy.id = oferty.budowa_id
        """
    ))
    op.execute(sa.text(
        """
        UPDATE dokumenty_magazynowe SET budowa = budowy.nazwa
        FROM budowy WHERE budowy.id = dokumenty_magazynowe.budowa_id
        """
    ))

    op.drop_constraint('fk_oferty_budowa_id_budowy', 'oferty', type_='foreignkey')
    op.drop_constraint(
        'fk_dokumenty_magazynowe_budowa_id_budowy', 'dokumenty_magazynowe', type_='foreignkey',
    )
    op.drop_column('oferty', 'budowa_id')
    op.drop_column('dokumenty_magazynowe', 'budowa_id')

    op.drop_index(op.f('ix_budowy_nazwa'), table_name='budowy')
    op.drop_table('budowy')

    sa.Enum(name='status_budowy').drop(op.get_bind(), checkfirst=True)
