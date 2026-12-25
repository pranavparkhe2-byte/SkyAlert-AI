"""add multi user architecture

Revision ID: 33d2d9b26ef5
Revises: b3bdfd69b670
Create Date: 2026-12-22
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '33d2d9b26ef5'
down_revision: Union[str, Sequence[str], None] = 'b3bdfd69b670'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    op.create_table(
        'users',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('full_name', sa.String(length=150), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('email_verified_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_users_email', 'users', ['email'], unique=True)

    op.create_table(
        'notification_preferences',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('hourly_updates', sa.Boolean(), nullable=False),
        sa.Column('morning_forecast', sa.Boolean(), nullable=False),
        sa.Column('morning_time', sa.String(length=5), nullable=False),
        sa.Column('rain_alerts', sa.Boolean(), nullable=False),
        sa.Column('temperature_alerts', sa.Boolean(), nullable=False),
        sa.Column('severe_weather_alerts', sa.Boolean(), nullable=False),
        sa.Column('humidity_alerts', sa.Boolean(), nullable=False),
        sa.Column('wind_alerts', sa.Boolean(), nullable=False),
        sa.Column('rain_probability_threshold', sa.Integer(), nullable=False),
        sa.Column('high_temperature_threshold', sa.Float(), nullable=False),
        sa.Column('low_temperature_threshold', sa.Float(), nullable=False),
        sa.Column('humidity_threshold', sa.Integer(), nullable=False),
        sa.Column('wind_speed_threshold', sa.Float(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id')
    )

    op.create_table(
        'telegram_link_tokens',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('token_hash', sa.String(length=255), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash')
    )
    op.create_index(
        'ix_telegram_link_tokens_user_id',
        'telegram_link_tokens',
        ['user_id'],
        unique=False
    )

    op.create_table(
        'user_auth_identities',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('provider', sa.String(length=30), nullable=False),
        sa.Column('provider_subject', sa.String(length=255), nullable=False),
        sa.Column('password_hash', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider', 'provider_subject', name='uq_auth_provider_subject')
    )
    op.create_index(
        'ix_user_auth_identities_user_id',
        'user_auth_identities',
        ['user_id'],
        unique=False
    )

    op.create_table(
        'user_locations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('location_id', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['location_id'], ['monitored_locations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'location_id', name='uq_user_location')
    )

    op.create_table(
        'weather_cache',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('location_id', sa.Integer(), nullable=False),
        sa.Column('weather_data', sa.JSON(), nullable=False),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['location_id'], ['monitored_locations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('location_id')
    )

    op.create_table(
        'notification_logs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('alert_id', sa.Integer(), nullable=True),
        sa.Column('channel', sa.String(length=30), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('delivered_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['alert_id'], ['weather_alerts.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(
        'ix_notification_logs_user_id',
        'notification_logs',
        ['user_id'],
        unique=False
    )

    op.add_column(
        'telegram_users',
        sa.Column('user_id', sa.Integer(), nullable=True)
    )
    op.create_index(
        'ix_telegram_users_user_id',
        'telegram_users',
        ['user_id'],
        unique=False
    )
    op.create_foreign_key(
        'fk_telegram_users_user_id_users',
        'telegram_users',
        'users',
        ['user_id'],
        ['id'],
        ondelete='SET NULL'
    )


def downgrade() -> None:
    """Downgrade schema."""

    op.drop_constraint(
        'fk_telegram_users_user_id_users',
        'telegram_users',
        type_='foreignkey'
    )
    op.drop_index('ix_telegram_users_user_id', table_name='telegram_users')
    op.drop_column('telegram_users', 'user_id')

    op.drop_index('ix_notification_logs_user_id', table_name='notification_logs')
    op.drop_table('notification_logs')

    op.drop_table('weather_cache')
    op.drop_table('user_locations')

    op.drop_index('ix_user_auth_identities_user_id', table_name='user_auth_identities')
    op.drop_table('user_auth_identities')

    op.drop_index('ix_telegram_link_tokens_user_id', table_name='telegram_link_tokens')
    op.drop_table('telegram_link_tokens')

    op.drop_table('notification_preferences')

    op.drop_index('ix_users_email', table_name='users')
    op.drop_table('users')
