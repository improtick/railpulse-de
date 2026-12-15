import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from railpulse.claims.simulate import (
    compensation_eur,
    decide,
    iban_de,
    iban_is_valid,
    latest_arrivals,
    plan_tickets,
    snapshot_paths,
)
from railpulse.ingest.store import MemoryStore
from railpulse.sources.db_openboards import BoardEvent

NOW = datetime(2026, 12, 15, 18, 0, tzinfo=UTC)


def arrival(delay_min: int, category: str = "ICE", journey: str = "j1", **kw) -> BoardEvent:
    planned = NOW - timedelta(minutes=90)
    return BoardEvent(
        journey_id=journey, eva="8000105", kind="arrival", category=category,
        journey_number="571", line=None, planned_utc=planned,
        effective_utc=planned + timedelta(minutes=delay_min), time_type="REAL",
        planned_platform=None, platform=None,
        is_cancelled=kw.get("cancelled", False), is_additional=False,
    )  # fmt: skip


def test_compensation_thresholds():
    assert compensation_eur(Decimal("100.00"), 59) == Decimal("0.00")
    assert compensation_eur(Decimal("100.00"), 60) == Decimal("25.00")
    assert compensation_eur(Decimal("100.00"), 120) == Decimal("50.00")
    assert compensation_eur(Decimal("19.99"), 60) == Decimal("5.00")  # half-up rounding


def test_decide_rejects_short_delays_and_small_amounts():
    assert decide(Decimal("80.00"), 45) == ("rejected", "below_60_min", Decimal(0))
    assert decide(Decimal("12.00"), 70) == ("rejected", "below_minimum_payout", Decimal(0))
    assert decide(Decimal("80.00"), 130) == ("approved", None, Decimal("40.00"))


def test_generated_ibans_are_valid_german_ibans():
    rng = random.Random(1)  # noqa: S311 - test data
    ibans = [iban_de(rng) for _ in range(200)]
    assert all(i.startswith("DE") and len(i) == 22 and iban_is_valid(i) for i in ibans)
    assert not iban_is_valid("DE00" + ibans[0][4:])


def test_latest_snapshot_wins():
    early, late = arrival(10), arrival(75)
    result = latest_arrivals([("b_1820", [late]), ("a_1800", [early])])
    assert [round(e.delay_min) for e in result] == [75]


def test_plan_skips_cancelled_future_and_short_delays():
    rng = random.Random(7)  # noqa: S311 - test data
    assert plan_tickets([arrival(5), arrival(90, cancelled=True)], NOW, rng) == []
    planned = plan_tickets([arrival(90, journey="late")], NOW, rng)
    assert 2 <= len(planned) <= 6  # long-distance train, 60+ min: several claimants
    assert {t.to_eva for t in planned} == {"8000105"}
    assert all(t.from_eva != "8000105" for t in planned)


def test_snapshot_paths_take_one_slot_every_20_minutes():
    store = MemoryStore()
    base = "landing/openboards/arrivals/date=2026-12-15/hour=17/"
    for minute in range(0, 60, 2):
        store.write(f"{base}8000105_20261215T17{minute:02d}Z.json", b"{}")
    paths = snapshot_paths(store, NOW, hours=1)
    assert [p[-10:-6] for p in paths] == ["1700", "1720", "1740"]
