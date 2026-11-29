"""Pruebas unitarias para el módulo de fenología."""

from datetime import date, timedelta

from app.services.engine.params import load_agronomy_params
from app.services.engine.phenology import stage_calendar, stage_for


def test_stage_for_lifecycle_boundaries():
    cfg = load_agronomy_params()
    sowing = date(2023, 11, 15)
    cycle = 115

    before = stage_for(sowing, cycle, date(2023, 11, 14), cfg)
    assert before.stage_id is None
    assert before.das == -1

    day_zero = stage_for(sowing, cycle, sowing, cfg)
    assert day_zero.stage_id == "VE"
    assert day_zero.das == 0

    mid_cycle = stage_for(sowing, cycle, sowing + timedelta(days=58), cfg)
    assert mid_cycle.stage_id == "R3-R4"
    assert 0.48 <= mid_cycle.cycle_fraction < 0.68

    last_day = stage_for(sowing, cycle, sowing + timedelta(days=cycle), cfg)
    assert last_day.stage_id == "R7-R8"
    assert last_day.das == cycle

    after = stage_for(sowing, cycle, sowing + timedelta(days=cycle + 1), cfg)
    assert after.stage_id == "harvested"
    assert after.kc == 0.0
    assert after.ky == 0.0


def test_stage_calendar_covers_full_cycle_without_gaps():
    cfg = load_agronomy_params()
    sowing = date(2023, 11, 15)
    cycle = 115

    cal = stage_calendar(sowing, cycle, cfg)
    assert len(cal) == len(cfg.phenology.stages)
    assert cal[0].start_date == sowing
    assert cal[-1].end_date == sowing + timedelta(days=cycle)

    for idx in range(1, len(cal)):
        assert cal[idx].start_date == cal[idx - 1].end_date + timedelta(days=1)
