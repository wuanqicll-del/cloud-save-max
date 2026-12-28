from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Double, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class SyncTask(Base):
    __tablename__ = "sync_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    uid: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="1")

    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    source_path: Mapped[str] = mapped_column(Text, nullable=False)
    target_type: Mapped[str] = mapped_column(String(16), nullable=False)
    target_path: Mapped[str] = mapped_column(Text, nullable=False)

    mode: Mapped[str] = mapped_column(String(16), nullable=False, server_default="one_way")
    strategy_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    addition_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    executions = relationship("SyncExecution", back_populates="sync_task", lazy="selectin", cascade="all, delete-orphan")
    snapshots = relationship("SyncFileSnapshot", back_populates="sync_task", lazy="selectin", cascade="all, delete-orphan")


class SyncSourceCleanup(Base):
    __tablename__ = 'sync_source_cleanup'
    __table_args__ = (Index('ix_sync_source_cleanup_owner', 'owner_uid'),)

    sync_uid: Mapped[str] = mapped_column(String(32), ForeignKey('sync_tasks.uid', ondelete='CASCADE'), primary_key=True)
    rel_path: Mapped[str] = mapped_column(Text, primary_key=True)
    owner_uid: Mapped[str] = mapped_column(String(64), primary_key=True)
    endpoints: Mapped[str] = mapped_column(Text, nullable=False)
    size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    modified_at: Mapped[float] = mapped_column(Double, nullable=False)
