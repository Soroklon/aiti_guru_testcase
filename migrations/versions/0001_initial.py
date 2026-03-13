"""initial schema

Revision ID: 0001
Revises:
Create Date: 2024-01-01 00:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column(
            "payment_status",
            sa.Enum("unpaid", "partially_paid", "paid", name="payment_status_enum"),
            nullable=False,
            server_default="unpaid",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("total_amount > 0", name="ck_orders_total_amount_positive"),
    )

    op.create_table(
        "payments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("orders.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column(
            "payment_type",
            sa.Enum("cash", "acquiring", name="payment_type_enum"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "pending", "completed", "refunded", "failed",
                name="payment_operation_status_enum",
            ),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("bank_payment_id", sa.String(255), nullable=True, unique=True),
        sa.Column("bank_status", sa.String(64), nullable=True),
        sa.Column("bank_paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("amount > 0", name="ck_payments_amount_positive"),
    )

    op.create_index("ix_payments_order_id", "payments", ["order_id"])
    op.create_index("ix_payments_bank_payment_id", "payments", ["bank_payment_id"])


def downgrade() -> None:
    op.drop_table("payments")
    op.drop_table("orders")
    op.execute("DROP TYPE payment_operation_status_enum")
    op.execute("DROP TYPE payment_type_enum")
    op.execute("DROP TYPE payment_status_enum")
