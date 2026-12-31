"""add v2 schema

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-31 13:51:01.771262

"""
from typing import Sequence, Union

from alembic import op
from alembic.util import CommandError
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'roles',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=50), nullable=False),
        sa.Column('created_at', sa.TIMESTAMP(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
        mysql_engine="InnoDB",
    )
    op.create_table(
        'model_predictions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('grievance_id', sa.Integer(), nullable=False),
        sa.Column('suggested_category', sa.String(length=100), nullable=False),
        sa.Column('score', sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column('model_version', sa.String(length=100), nullable=False),
        sa.Column('latency_ms', sa.Integer(), nullable=False),
        sa.Column('manual_review_required', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.TIMESTAMP(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.CheckConstraint('latency_ms >= 0', name='ck_prediction_latency'),
        sa.CheckConstraint('score BETWEEN 0 AND 100', name='ck_prediction_score'),
        sa.ForeignKeyConstraint(['grievance_id'], ['grievances.id']),
        sa.PrimaryKeyConstraint('id'),
        mysql_engine="InnoDB",
    )
    op.create_index('ix_predictions_grievance_time', 'model_predictions', ['grievance_id', 'created_at'], unique=False)
    op.create_table(
        'users',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('username', sa.String(length=100), nullable=False),
        sa.Column('password_hash', sa.String(length=255), nullable=False),
        sa.Column('role_id', sa.Integer(), nullable=False),
        sa.Column('department', sa.String(length=150), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('0'), nullable=False),
        sa.Column('created_at', sa.TIMESTAMP(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['role_id'], ['roles.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('username'),
        mysql_engine="InnoDB",
    )
    op.create_table(
        'grievance_duplicates',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('grievance_id', sa.Integer(), nullable=False),
        sa.Column('related_id', sa.Integer(), nullable=False),
        sa.Column('similarity', sa.Numeric(precision=7, scale=6), nullable=False),
        sa.Column('model_version', sa.String(length=100), nullable=False),
        sa.Column('decision', sa.String(length=20), server_default=sa.text("'pending'"), nullable=False),
        sa.Column('reviewer_id', sa.Integer(), nullable=True),
        sa.Column('reviewed_at', sa.TIMESTAMP(), nullable=True),
        sa.Column('created_at', sa.TIMESTAMP(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.CheckConstraint("decision IN ('pending', 'confirmed', 'rejected')", name='ck_duplicate_decision'),
        sa.CheckConstraint('grievance_id < related_id', name='ck_duplicate_order'),
        sa.CheckConstraint('similarity BETWEEN -1 AND 1', name='ck_cosine_similarity'),
        sa.ForeignKeyConstraint(['grievance_id'], ['grievances.id']),
        sa.ForeignKeyConstraint(['related_id'], ['grievances.id']),
        sa.ForeignKeyConstraint(['reviewer_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('grievance_id', 'related_id', name='uq_duplicate_pair'),
        mysql_engine="InnoDB",
    )
    op.create_table(
        'grievance_history',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('grievance_id', sa.Integer(), nullable=False),
        sa.Column('actor_id', sa.Integer(), nullable=False),
        sa.Column('previous_status', sa.String(length=30), nullable=True),
        sa.Column('new_status', sa.String(length=30), nullable=False),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('created_at', sa.TIMESTAMP(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id']),
        sa.ForeignKeyConstraint(['grievance_id'], ['grievances.id']),
        sa.PrimaryKeyConstraint('id'),
        mysql_engine="InnoDB",
    )
    op.create_index('ix_history_grievance_time', 'grievance_history', ['grievance_id', 'created_at'], unique=False)
    op.create_table(
        'model_feedback',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('prediction_id', sa.Integer(), nullable=False),
        sa.Column('reviewer_id', sa.Integer(), nullable=False),
        sa.Column('corrected_category', sa.String(length=100), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('verified', sa.Boolean(), server_default=sa.text('0'), nullable=False),
        sa.Column('created_at', sa.TIMESTAMP(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['prediction_id'], ['model_predictions.id']),
        sa.ForeignKeyConstraint(['reviewer_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        mysql_engine="InnoDB",
    )
    op.add_column('grievances', sa.Column('tracking_secret_hash', sa.String(length=255), server_default=sa.text('NULL'), nullable=True))
    op.create_index('ix_grievances_created_at', 'grievances', ['created_at'], unique=False)
    op.create_index('ix_grievances_department_status', 'grievances', ['department', 'status'], unique=False)
    op.create_index('ix_grievances_status', 'grievances', ['status'], unique=False)


def downgrade() -> None:
    """Roll back unused V2 structures only, with writers stopped."""
    connection = op.get_bind()
    for table in (
        "model_feedback", "grievance_history", "grievance_duplicates",
        "users", "model_predictions", "roles",
    ):
        if connection.exec_driver_sql(f"SELECT 1 FROM {table} LIMIT 1").first():
            raise CommandError(f"Cannot drop populated {table}. Restore or migrate data first.")
    if connection.exec_driver_sql(
        "SELECT 1 FROM grievances WHERE tracking_secret_hash IS NOT NULL LIMIT 1"
    ).first():
        raise CommandError("Cannot drop existing tracking hashes.")

    op.drop_index('ix_grievances_status', table_name='grievances')
    op.drop_index('ix_grievances_department_status', table_name='grievances')
    op.drop_index('ix_grievances_created_at', table_name='grievances')
    op.drop_column('grievances', 'tracking_secret_hash')
    op.drop_table('model_feedback')
    op.drop_table('grievance_history')
    op.drop_table('grievance_duplicates')
    op.drop_table('users')
    op.drop_table('model_predictions')
    op.drop_table('roles')
