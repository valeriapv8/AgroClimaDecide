"""Modelo multiplicativo de rendimiento relativo FAO-33 por etapa fenológica."""

import pandas as pd
from pydantic import BaseModel

from app.services.engine.params import AgronomyConfig, load_agronomy_params


class StageYieldDetail(BaseModel):
    """Detalle de aporte al rendimiento relativo por etapa."""

    stage_id: str
    ky: float
    sum_eta: float
    sum_etc: float
    stage_factor: float


def yield_factor_by_stage(
    water_balance_df: pd.DataFrame,
    cfg: AgronomyConfig | None = None,
) -> list[StageYieldDetail]:
    """Calcula el factor FAO-33 de cada etapa presente en el balance hídrico."""
    if water_balance_df.empty:
        return []

    ky_map: dict[str, float] = {}
    if cfg is not None:
        ky_map = {st.id: st.ky for st in cfg.phenology.stages}
    else:
        params = load_agronomy_params()
        ky_map = {st.id: st.ky for st in params.phenology.stages}

    details: list[StageYieldDetail] = []
    # Preservar orden de aparición en el ciclo
    for stage_id, group in water_balance_df.groupby("stage", sort=False):
        if stage_id is None or stage_id == "harvested":
            continue
        stage_str = str(stage_id)
        sum_eta = float(group["eta"].sum())
        sum_etc = float(group["etc"].sum())
        ky = float(ky_map.get(stage_str, group["ky"].iloc[0]))

        if sum_etc <= 0.0:
            factor = 1.0
        else:
            ratio = min(1.0, max(0.0, sum_eta / sum_etc))
            raw_factor = 1.0 - ky * (1.0 - ratio)
            factor = min(1.0, max(0.0, raw_factor))

        details.append(
            StageYieldDetail(
                stage_id=stage_str,
                ky=ky,
                sum_eta=sum_eta,
                sum_etc=sum_etc,
                stage_factor=factor,
            )
        )

    return details


def yield_factor(
    water_balance_df: pd.DataFrame,
    cfg: AgronomyConfig | None = None,
) -> float:
    """Calcula Ya/Ym multiplicativo en [0, 1] usando FAO-33 por etapa."""
    details = yield_factor_by_stage(water_balance_df, cfg=cfg)
    factor = 1.0
    for d in details:
        factor *= d.stage_factor
    return min(1.0, max(0.0, factor))
