"""record which AI model wrote an article

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('blog_articles', sa.Column('written_by', sa.String(length=100), server_default='', nullable=False))


def downgrade() -> None:
    op.drop_column('blog_articles', 'written_by')
