"""Modelo fenológico de la soya basado en días después de la siembra (DDS).

Simplificación documentada: Kc y Ky se mantienen constantes dentro de cada etapa
fenológica definida en config/agronomy.yaml, en lugar de interpolar linealmente
entre etapas como sugiere el método continuo de FAO-56.
"""

from datetime import date, timedelta

from pydantic import BaseModel

from app.services.engine.params import AgronomyConfig, load_agronomy_params


class StageInfo(BaseModel):
    """Estado fenológico puntual de un lote en una fecha determinada."""

    stage_id: str | None
    das: int
    cycle_fraction: float
    kc: float
    ky: float


class StageCalendarEntry(BaseModel):
    """Entrada de calendario por etapa fenológica."""

    stage_id: str
    start_date: date
    end_date: date
    kc: float
    ky: float


def stage_for(
    sowing_date: date,
    cycle_days: int,
    on_date: date,
    cfg: AgronomyConfig | None = None,
) -> StageInfo:
    """Devuelve la etapa fenológica, DDS, fracción de ciclo, Kc y Ky para una fecha."""
    if cycle_days <= 0:
        raise ValueError(f"cycle_days debe ser > 0 (recibido: {cycle_days}).")

    params = cfg or load_agronomy_params()
    das = (on_date - sowing_date).days

    if das < 0:
        return StageInfo(
            stage_id=None,
            das=das,
            cycle_fraction=0.0,
            kc=0.0,
            ky=0.0,
        )

    frac = das / float(cycle_days)
    if das > cycle_days:
        return StageInfo(
            stage_id="harvested",
            das=das,
            cycle_fraction=frac,
            kc=0.0,
            ky=0.0,
        )

    stages = params.phenology.stages
    for idx, st in enumerate(stages):
        is_last = idx == len(stages) - 1
        if st.fraction_start <= frac < st.fraction_end or (is_last and frac <= st.fraction_end + 1e-9):
            return StageInfo(
                stage_id=st.id,
                das=das,
                cycle_fraction=min(frac, 1.0),
                kc=st.kc,
                ky=st.ky,
            )

    last = stages[-1]
    return StageInfo(
        stage_id=last.id,
        das=das,
        cycle_fraction=1.0,
        kc=last.kc,
        ky=last.ky,
    )


def stage_calendar(
    sowing_date: date,
    cycle_days: int,
    cfg: AgronomyConfig | None = None,
) -> list[StageCalendarEntry]:
    """Construye el calendario completo de etapas desde siembra hasta fin de ciclo sin huecos."""
    if cycle_days <= 0:
        raise ValueError(f"cycle_days debe ser > 0 (recibido: {cycle_days}).")

    params = cfg or load_agronomy_params()
    stages = params.phenology.stages
    calendar: list[StageCalendarEntry] = []

    current_start = sowing_date
    harvest_date = sowing_date + timedelta(days=cycle_days)

    for idx, st in enumerate(stages):
        is_last = idx == len(stages) - 1
        if is_last:
            end_date = harvest_date
        else:
            end_offset = max(
                (current_start - sowing_date).days,
                round(st.fraction_end * cycle_days) - 1,
            )
            end_date = min(harvest_date, sowing_date + timedelta(days=end_offset))

        calendar.append(
            StageCalendarEntry(
                stage_id=st.id,
                start_date=current_start,
                end_date=end_date,
                kc=st.kc,
                ky=st.ky,
            )
        )
        current_start = end_date + timedelta(days=1)

    return calendar
