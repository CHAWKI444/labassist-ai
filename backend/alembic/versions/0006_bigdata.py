"""bigdata: datasets, jobs, stream metrics

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-29 01:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "bigdata_datasets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("file_type", sa.String(length=20), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=True),
        sa.Column("column_count", sa.Integer(), nullable=True),
        sa.Column("staging_relpath", sa.String(length=512), nullable=False),
        sa.Column("columns", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_bigdata_datasets_user_id", "bigdata_datasets", ["user_id"])
    op.create_index("ix_bigdata_datasets_expires_at", "bigdata_datasets", ["expires_at"])
    op.create_index("ix_bigdata_datasets_user_created", "bigdata_datasets", ["user_id", "created_at"])

    op.create_table(
        "bigdata_jobs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("dataset_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("engine", sa.String(length=20), nullable=True),
        sa.Column("engine_requested", sa.String(length=20), nullable=False),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("row_count", sa.Integer(), nullable=True),
        sa.Column("column_count", sa.Integer(), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("quality_score", sa.Float(), nullable=True),
        sa.Column("missing_cells", sa.Integer(), nullable=True),
        sa.Column("duplicate_rows", sa.Integer(), nullable=True),
        sa.Column("anomaly_count", sa.Integer(), nullable=True),
        sa.Column("parquet_relpath", sa.String(length=512), nullable=True),
        sa.Column("partition_column", sa.String(length=120), nullable=True),
        sa.Column("results", sa.JSON(), nullable=True),
        sa.Column("nlp_summary", sa.JSON(), nullable=True),
        sa.Column("ai_summary", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["dataset_id"], ["bigdata_datasets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_bigdata_jobs_user_id", "bigdata_jobs", ["user_id"])
    op.create_index("ix_bigdata_jobs_dataset_id", "bigdata_jobs", ["dataset_id"])
    op.create_index("ix_bigdata_jobs_status", "bigdata_jobs", ["status"])
    op.create_index("ix_bigdata_jobs_expires_at", "bigdata_jobs", ["expires_at"])
    op.create_index("ix_bigdata_jobs_user_created", "bigdata_jobs", ["user_id", "created_at"])

    op.create_table(
        "bigdata_stream_metrics",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_seconds", sa.Integer(), nullable=False),
        sa.Column("events", sa.Integer(), nullable=False),
        sa.Column("events_per_second", sa.Float(), nullable=False),
        sa.Column("anomaly_count", sa.Integer(), nullable=False),
        sa.Column("invalid_count", sa.Integer(), nullable=False),
        sa.Column("stats", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_bigdata_stream_metrics_window_start", "bigdata_stream_metrics", ["window_start"])
    op.create_index("ix_bigdata_stream_window", "bigdata_stream_metrics", ["window_start"])


def downgrade() -> None:
    op.drop_index("ix_bigdata_stream_window", table_name="bigdata_stream_metrics")
    op.drop_index("ix_bigdata_stream_metrics_window_start", table_name="bigdata_stream_metrics")
    op.drop_table("bigdata_stream_metrics")
    op.drop_index("ix_bigdata_jobs_user_created", table_name="bigdata_jobs")
    op.drop_index("ix_bigdata_jobs_expires_at", table_name="bigdata_jobs")
    op.drop_index("ix_bigdata_jobs_status", table_name="bigdata_jobs")
    op.drop_index("ix_bigdata_jobs_dataset_id", table_name="bigdata_jobs")
    op.drop_index("ix_bigdata_jobs_user_id", table_name="bigdata_jobs")
    op.drop_table("bigdata_jobs")
    op.drop_index("ix_bigdata_datasets_user_created", table_name="bigdata_datasets")
    op.drop_index("ix_bigdata_datasets_expires_at", table_name="bigdata_datasets")
    op.drop_index("ix_bigdata_datasets_user_id", table_name="bigdata_datasets")
    op.drop_table("bigdata_datasets")
