"""Modelos ORM mínimos para lotes y snapshots de backtest."""

from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Lot(Base):
    """Lote de soya registrado por un productor o generado como simulación."""

    __tablename__ = "lots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    zone_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    owner_ref: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    hectares: Mapped[float] = mapped_column(Float, nullable=False)
    sowing_date: Mapped[date] = mapped_column(Date, nullable=False)
    cycle_days: Mapped[int] = mapped_column(Integer, nullable=False)
    cycle_days_assumption: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    geometry_geojson: Mapped[str] = mapped_column(Text, nullable=False)
    geometry_source: Mapped[str] = mapped_column(String(32), default="point_buffer", nullable=False)
    data_origin: Mapped[str] = mapped_column(String(32), default="real", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)


class BacktestSnapshot(Base):
    """Frame precalculado de la simulación histórica para animar el replay."""

    __tablename__ = "backtest_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    zone_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    campaign: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    frame_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)
