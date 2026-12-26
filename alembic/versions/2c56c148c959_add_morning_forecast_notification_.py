"""add morning forecast notification tracking

Revision ID: 2c56c148c959
Revises: d7ea4164d938
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '2c56c148c959'
down_revision: Union[str, Sequence[str], None] = 'd7ea4164d938'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'notification_logs',
        sa.Column(
            'morning_forecast_log_id',
            sa.Integer(),
            nullable=True
        )
    )

    op.create_foreign_key(
        'fk_notification_logs_morning_forecast',
        'notification_logs',
        'morning_forecast_logs',
        ['morning_forecast_log_id'],
        ['id'],
        ondelete='CASCADE'
    )

    op.create_index(
        'uq_notification_user_morning_forecast_channel',
        'notification_logs',
        ['user_id', 'morning_forecast_log_id', 'channel'],
        unique=True,
        postgresql_where=sa.text(
            'morning_forecast_log_id IS NOT NULL'
        )
    )


def downgrade() -> None:
    op.drop_index(
        'uq_notification_user_morning_forecast_channel',
        table_name='notification_logs'
    )

    op.drop_constraint(
        'fk_notification_logs_morning_forecast',
        'notification_logs',
        type_='foreignkey'
    )

    op.drop_column(
        'notification_logs',
        'morning_forecast_log_id'
    )
