"""AI providers and their encrypted keys move into the database

Revision ID: 0002
Revises: 0001
"""

import uuid

import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

# Frozen copy of the built-in values, so later changes to the app do not affect this migration.
BUILTIN = {
    'gemini': ('Google Gemini', 'gemini', 'gemini-3.5-flash-lite', 'gemini-3.8-flash'),
    'grok': ('xAI Grok', 'responses', 'grok-4.3', 'grok-4.3'),
}


def upgrade() -> None:
    table = op.create_table('ai_providers',
    sa.Column('slug', sa.String(length=30), nullable=False),
    sa.Column('name', sa.String(length=60), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('base_url', sa.String(length=300), nullable=False),
    sa.Column('light_model', sa.String(length=100), nullable=False),
    sa.Column('heavy_model', sa.String(length=100), nullable=False),
    sa.Column('encrypted_key', sa.Text(), nullable=True),
    sa.Column('key_hint', sa.String(length=4), nullable=False),
    sa.Column('is_builtin', sa.Boolean(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_providers')),
    sa.UniqueConstraint('slug', name=op.f('uq_ai_providers_slug'))
    )
    op.create_index(op.f('ix_ai_providers_created_at'), 'ai_providers', ['created_at'], unique=False)

    # Keep model names that were already customised in AI Settings.
    config = op.get_bind().scalar(sa.text("SELECT config FROM blog_automation_settings WHERE key = 'default'")) or {}
    for slug, (name, kind, light, heavy) in BUILTIN.items():
        models = config.get(f'{slug}_models') or {}
        op.bulk_insert(table, [{
            'id': uuid.uuid4(), 'slug': slug, 'name': name, 'kind': kind, 'base_url': '', 'key_hint': '', 'is_builtin': True,
            'light_model': models.get('light') or light, 'heavy_model': models.get('heavy') or heavy,
        }])


def downgrade() -> None:
    op.drop_index(op.f('ix_ai_providers_created_at'), table_name='ai_providers')
    op.drop_table('ai_providers')
