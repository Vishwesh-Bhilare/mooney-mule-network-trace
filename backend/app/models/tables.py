"""PostgreSQL schema for TRACE (local Postgres; see docs/architecture.md §4).

Planned tables from the backlog: accounts, transactions, account_features,
network_alerts, investigations, evidence, audit_logs — plus datasets/analyses/
network_members so an upload->analysis run is fully persisted and survives a
restart. PostgreSQL is the record of truth; the local Neo4j mirror (explicit
load, see services/graph_persistence.py) holds the account/transfer graph for
graph queries, NetworkX stays for batch analysis.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from backend.app.core.database import Base

# JSONB on PostgreSQL, plain JSON elsewhere (e.g. a local SQLite test DB).
JSONType = JSON().with_variant(JSONB, "postgresql")


def _uuid() -> str:
    return str(uuid.uuid4())


class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    filename: Mapped[str | None] = mapped_column(String(255))
    validation_report: Mapped[dict | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)

    accounts: Mapped[list["Account"]] = relationship(cascade="all, delete-orphan", back_populates="dataset")
    transactions: Mapped[list["Transaction"]] = relationship(cascade="all, delete-orphan")
    analyses: Mapped[list["Analysis"]] = relationship(cascade="all, delete-orphan")


class Account(Base):
    """One account within one uploaded dataset. Composite PK keeps ids queryable."""

    __tablename__ = "accounts"

    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("datasets.id", ondelete="CASCADE"), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    account_type: Mapped[str | None] = mapped_column(String(32))
    first_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    dataset: Mapped["Dataset"] = relationship(back_populates="accounts")


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "transaction_id", name="uq_transactions_dataset_tx"),
        ForeignKeyConstraint(
            ["dataset_id", "source_account"], ["accounts.dataset_id", "accounts.account_id"],
            name="fk_transactions_source_account", ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["dataset_id", "destination_account"], ["accounts.dataset_id", "accounts.account_id"],
            name="fk_transactions_destination_account", ondelete="CASCADE"),
    )

    # Integer on SQLite (autoincrements), BIGINT on PostgreSQL (see JSONType note above).
    id: Mapped[int] = mapped_column(Integer().with_variant(BigInteger, "postgresql"),
                                    primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("datasets.id", ondelete="CASCADE"), index=True, nullable=False)
    transaction_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    source_account: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    destination_account: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(20, 4), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(32), default="TRANSFER", nullable=False)
    channel: Mapped[str] = mapped_column(String(32), default="UNKNOWN", nullable=False)
    label: Mapped[str | None] = mapped_column(String(64))


class Analysis(Base):
    __tablename__ = "analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("datasets.id", ondelete="CASCADE"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="done", nullable=False)
    network_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    features: Mapped[list["AccountFeature"]] = relationship(cascade="all, delete-orphan")
    networks: Mapped[list["NetworkAlert"]] = relationship(cascade="all, delete-orphan")


class AccountFeature(Base):
    """Per-analysis behaviour features + TAMR signals (the pipeline scores DataFrame, persisted)."""

    __tablename__ = "account_features"

    analysis_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("analyses.id", ondelete="CASCADE"), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(128), primary_key=True, index=True)

    # Behavioural features (intelligence/features/behaviour.py)
    in_n: Mapped[float | None] = mapped_column(Float)
    out_n: Mapped[float | None] = mapped_column(Float)
    in_sum: Mapped[float | None] = mapped_column(Float)
    out_sum: Mapped[float | None] = mapped_column(Float)
    in_mean: Mapped[float | None] = mapped_column(Float)
    out_mean: Mapped[float | None] = mapped_column(Float)
    in_std: Mapped[float | None] = mapped_column(Float)
    out_std: Mapped[float | None] = mapped_column(Float)
    in_cp: Mapped[float | None] = mapped_column(Float)
    out_cp: Mapped[float | None] = mapped_column(Float)
    in_vel: Mapped[float | None] = mapped_column(Float)
    out_vel: Mapped[float | None] = mapped_column(Float)
    io_ratio: Mapped[float | None] = mapped_column(Float)
    vol_ratio: Mapped[float | None] = mapped_column(Float)
    degree: Mapped[float | None] = mapped_column(Float)
    burst_1h: Mapped[float | None] = mapped_column(Float)
    burst_share: Mapped[float | None] = mapped_column(Float)
    # Temporal pass-through (St inputs)
    fwd_frac: Mapped[float | None] = mapped_column(Float)
    fwd_n: Mapped[float | None] = mapped_column(Float)
    dwell_med_h: Mapped[float | None] = mapped_column(Float)
    # Structural signals (Sg inputs)
    betweenness: Mapped[float | None] = mapped_column(Float)
    degree_c: Mapped[float | None] = mapped_column(Float)
    community: Mapped[int | None] = mapped_column(Integer)
    community_size: Mapped[int | None] = mapped_column(Integer)
    in_temporal_cycle: Mapped[bool | None] = mapped_column(Boolean)
    # TAMR signals, weighted contributions and final risk R
    sg: Mapped[float | None] = mapped_column("Sg", Float)
    sb: Mapped[float | None] = mapped_column("Sb", Float)
    st: Mapped[float | None] = mapped_column("St", Float)
    sf: Mapped[float | None] = mapped_column("Sf", Float)
    c_sg: Mapped[float | None] = mapped_column("c_Sg", Float)
    c_sb: Mapped[float | None] = mapped_column("c_Sb", Float)
    c_st: Mapped[float | None] = mapped_column("c_St", Float)
    c_sf: Mapped[float | None] = mapped_column("c_Sf", Float)
    risk: Mapped[float | None] = mapped_column("R", Float, index=True)
    # Evidence-derived
    ev_depth: Mapped[int | None] = mapped_column(Integer)
    factors: Mapped[list | None] = mapped_column(JSONType, default=list)


class NetworkAlert(Base):
    __tablename__ = "network_alerts"
    __table_args__ = (UniqueConstraint("analysis_id", "network_id", name="uq_networks_analysis_net"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    analysis_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("analyses.id", ondelete="CASCADE"), index=True, nullable=False)
    network_id: Mapped[str] = mapped_column(String(32), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    risk: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    mean_risk: Mapped[float | None] = mapped_column(Float)
    p90_risk: Mapped[float | None] = mapped_column(Float)
    coordination: Mapped[float | None] = mapped_column(Float)
    internal_volume: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)

    members: Mapped[list["NetworkMember"]] = relationship(cascade="all, delete-orphan")


class NetworkMember(Base):
    __tablename__ = "network_members"

    network_alert_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("network_alerts.id", ondelete="CASCADE"), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(128), primary_key=True, index=True)
    risk: Mapped[float | None] = mapped_column(Float)


class Evidence(Base):
    """Evidence rows linked to an analysis/account/network (chain & cycle transaction IDs)."""

    __tablename__ = "evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    analysis_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("analyses.id", ondelete="CASCADE"), index=True, nullable=False)
    account_id: Mapped[str | None] = mapped_column(String(128), index=True)
    network_alert_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("network_alerts.id", ondelete="SET NULL"))
    evidence_type: Mapped[str] = mapped_column(String(32), nullable=False)  # chain | cycle | factors
    tx_ids: Mapped[list | None] = mapped_column(JSONType, default=list)
    detail: Mapped[dict | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)


class Investigation(Base):
    """Investigation case (served by /api/cases)."""

    __tablename__ = "investigations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    analysis_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("analyses.id", ondelete="SET NULL"), index=True)
    network_alert_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("network_alerts.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())


class AccountControl(Base):
    """Admin control state for one account within one analysis (TRACE-internal).

    TRACE is an analyst-support system: a control row is only a status flag
    inside TRACE (held / risk_reported / released) recorded by a logged-in
    admin. It does not stop, freeze or alter any real bank transaction or
    account. Current-state row (unique per analysis+account); every change
    is also written to audit_logs.
    """

    __tablename__ = "account_controls"
    __table_args__ = (UniqueConstraint("analysis_id", "account_id",
                                       name="uq_account_controls_analysis_account"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    analysis_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("analyses.id", ondelete="CASCADE"), index=True, nullable=False)
    account_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    transaction_id: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), default="held", nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), onupdate=func.now(), server_default=func.now())


class CyberComplaint(Base):
    """Draft -> verified -> filed cyber-crime complaint for one flagged network.

    Generated by the self-attention report (intelligence/attention_report.py)
    from a single NetworkAlert; an admin must cross-verify it (checklist +
    notes) before it can be filed. Filing records the complaint reference and
    marks the network's accounts `complaint_filed` in TRACE — action on a real
    bank account/holder is taken by the bank or cyber cell on the filed
    complaint, never by TRACE itself.
    """

    __tablename__ = "cyber_complaints"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    analysis_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("analyses.id", ondelete="CASCADE"), index=True, nullable=False)
    network_alert_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("network_alerts.id", ondelete="SET NULL"), index=True)
    network_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    primary_subject_account_id: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), default="draft", index=True, nullable=False)
    # draft | verified | rejected | filed
    report: Mapped[dict | None] = mapped_column(JSONType, default=dict)
    report_markdown: Mapped[str | None] = mapped_column(Text)
    checklist: Mapped[dict | None] = mapped_column(JSONType, default=dict)
    verification_notes: Mapped[str | None] = mapped_column(Text)
    verified_by: Mapped[str | None] = mapped_column(String(128))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    complaint_ref: Mapped[str | None] = mapped_column(String(64), index=True)
    external_reference: Mapped[str | None] = mapped_column(String(128))
    filing_notes: Mapped[str | None] = mapped_column(Text)
    filed_by: Mapped[str | None] = mapped_column(String(128))
    filed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer().with_variant(BigInteger, "postgresql"),
                                    primary_key=True, autoincrement=True)
    actor: Mapped[str | None] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(64), index=True)
    entity_id: Mapped[str | None] = mapped_column(String(128), index=True)
    detail: Mapped[dict | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)
