"""add locations and custom location types; location on collection entries and decks

Revision ID: d5e6f7a8b9c0
Revises: 2cb17909a6b1
Create Date: 2026-11-09

Collection entries become unique per location as well: the same printing, foil, condition and
language can now have one entry per location. Entries without a location get their own partial
unique index, since NULL location_ids never collide in the widened unique constraint.
"""
from alembic import op
import sqlalchemy as sa

revision = 'd5e6f7a8b9c0'
down_revision = '2cb17909a6b1'
branch_labels = None
depends_on = None

ENTRY_IDENTITY = ['user_id', 'card_id', 'foil', 'condition', 'language']
UNASSIGNED_WHERE = sa.text('location_id IS NULL')


def upgrade() -> None:
    op.create_table(
        'custom_location_types',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('name', sa.String(length=50), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'name', name='uq_custom_location_type'),
    )
    op.create_index(op.f('ix_custom_location_types_id'), 'custom_location_types', ['id'], unique=False)

    op.create_table(
        'locations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('custom_type_id', sa.Integer(), sa.ForeignKey('custom_location_types.id'), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_locations_id'), 'locations', ['id'], unique=False)
    op.create_index(op.f('ix_locations_user_id'), 'locations', ['user_id'], unique=False)

    with op.batch_alter_table('collection_entries') as batch_op:
        batch_op.add_column(sa.Column('location_id', sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column('showroom_show_location', sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.create_foreign_key(
            'fk_collection_entries_location_id', 'locations', ['location_id'], ['id']
        )
        batch_op.drop_constraint('uq_collection_entry', type_='unique')
        batch_op.create_unique_constraint('uq_collection_entry', ENTRY_IDENTITY + ['location_id'])
    op.create_index(
        op.f('ix_collection_entries_location_id'), 'collection_entries', ['location_id'], unique=False
    )
    op.create_index(
        'uq_collection_entry_unassigned', 'collection_entries', ENTRY_IDENTITY, unique=True,
        sqlite_where=UNASSIGNED_WHERE, postgresql_where=UNASSIGNED_WHERE,
    )

    with op.batch_alter_table('decks') as batch_op:
        batch_op.add_column(sa.Column('location_id', sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column('showroom_show_location', sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.create_foreign_key('fk_decks_location_id', 'locations', ['location_id'], ['id'])
    op.create_index(op.f('ix_decks_location_id'), 'decks', ['location_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_decks_location_id'), table_name='decks')
    with op.batch_alter_table('decks') as batch_op:
        batch_op.drop_constraint('fk_decks_location_id', type_='foreignkey')
        batch_op.drop_column('showroom_show_location')
        batch_op.drop_column('location_id')

    op.drop_index('uq_collection_entry_unassigned', table_name='collection_entries')
    op.drop_index(op.f('ix_collection_entries_location_id'), table_name='collection_entries')
    with op.batch_alter_table('collection_entries') as batch_op:
        batch_op.drop_constraint('uq_collection_entry', type_='unique')
        batch_op.drop_constraint('fk_collection_entries_location_id', type_='foreignkey')
        batch_op.drop_column('showroom_show_location')
        batch_op.drop_column('location_id')
        batch_op.create_unique_constraint('uq_collection_entry', ENTRY_IDENTITY)

    op.drop_index(op.f('ix_locations_user_id'), table_name='locations')
    op.drop_index(op.f('ix_locations_id'), table_name='locations')
    op.drop_table('locations')
    op.drop_index(op.f('ix_custom_location_types_id'), table_name='custom_location_types')
    op.drop_table('custom_location_types')
