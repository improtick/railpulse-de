"""Simulated passengers who claim compensation for real delays (Fahrgastrechte).

Claims are planned from arrivals the ingestion function already landed, so every
claim points at a real journey and the silver layer can check the reported delay
against the observed one. The back office then moves claims along: decide, pay,
or the passenger withdraws (a delete, so CDC sees inserts, updates and deletes).
"""

from __future__ import annotations

import random
import re
import string
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

import psycopg

from railpulse.ingest.config import HUBS
from railpulse.ingest.jobs import ROOT
from railpulse.ingest.store import RawStore
from railpulse.sources.db_openboards import BoardEvent, parse_board

LONG_DISTANCE = {"ICE", "IC", "EC", "ECE", "RJ", "RJX", "NJ", "FLX", "TGV"}
# Fahrgastrechte: 25 % from 60 min late, 50 % from 120 min, nothing paid below 4 EUR.
RATE_60, RATE_120 = Decimal("0.25"), Decimal("0.50")
MIN_PAYOUT = Decimal("4.00")
CLAIM_FROM_MIN = 20  # some passengers also claim for shorter delays; those get rejected
SNAPSHOT_EVERY_MIN = 20  # one snapshot per 20 min covers every arrival (window: 20 back)

FIRST = ["Anna", "Lukas", "Mia", "Leon", "Emma", "Finn", "Hannah", "Jonas", "Lea", "Paul",
         "Sophie", "Felix", "Marie", "Ben", "Lena", "Elias", "Jürgen", "Özlem", "Björn",
         "Zoë"]  # fmt: skip
LAST = ["Müller", "Schmidt", "Schneider", "Fischer", "Weber", "Meyer", "Wagner", "Becker",
        "Schulz", "Hoffmann", "Koch", "Richter", "Klein", "Wolf", "Schröder", "Neumann",
        "Yılmaz", "Kaya", "Nowak", "Groß"]  # fmt: skip

_SLOT = re.compile(r"/(\d{7,8})_(\d{8}T\d{4})Z\.json$")


@dataclass(frozen=True, slots=True)
class Ticket:
    """One planned ticket with its claim, before it is written to the database."""

    journey_id: str
    train_category: str
    train_number: str
    from_eva: str
    to_eva: str
    planned_arrival: datetime
    price_eur: Decimal
    travel_class: int
    reported_delay_min: int


def compensation_eur(price: Decimal, delay_min: int) -> Decimal:
    """Legal compensation for a delay at the destination, before the 4 EUR minimum."""
    rate = RATE_120 if delay_min >= 120 else RATE_60 if delay_min >= 60 else Decimal(0)
    return (price * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def decide(price: Decimal, reported_delay_min: int) -> tuple[str, str | None, Decimal]:
    """Back-office decision: (status, reject_reason, compensation)."""
    amount = compensation_eur(price, reported_delay_min)
    if reported_delay_min < 60:
        return "rejected", "below_60_min", Decimal(0)
    if amount < MIN_PAYOUT:
        return "rejected", "below_minimum_payout", Decimal(0)
    return "approved", None, amount


def iban_de(rng: random.Random) -> str:
    """A random German IBAN with a valid check number (fake, never a real account)."""
    bban = "".join(rng.choices(string.digits, k=18))
    check = 98 - int(bban + "131400") % 97  # D=13, E=14, then "00"
    return f"DE{check:02d}{bban}"


def iban_is_valid(iban: str) -> bool:
    """ISO 13616 mod-97 check."""
    moved = iban[4:] + iban[:4]
    digits = "".join(str(int(c, 36)) for c in moved)
    return int(digits) % 97 == 1


def ticket_price(category: str, rng: random.Random) -> tuple[Decimal, int]:
    """Price in EUR and travel class; long-distance tickets cost more, 1st class 60 % more."""
    low, high = (24.90, 149.90) if category in LONG_DISTANCE else (4.90, 29.90)
    first = rng.random() < 0.15
    price = rng.uniform(low, high) * (1.6 if first else 1.0)
    return Decimal(f"{price:.2f}"), 1 if first else 2


def snapshot_paths(store: RawStore, now: datetime, hours: int) -> list[str]:
    """Arrival files from the last ``hours``, one slot every 20 minutes per hub."""
    paths: list[str] = []
    for h in range(hours, -1, -1):
        ts = now - timedelta(hours=h)
        prefix = f"{ROOT}/openboards/arrivals/date={ts:%Y-%m-%d}/hour={ts:%H}/"
        for path in store.list_paths(prefix):
            m = _SLOT.search(path)
            if m and int(m.group(2)[-2:]) % SNAPSHOT_EVERY_MIN == 0:
                paths.append(path)
    return paths


def latest_arrivals(snapshots: list[tuple[str, list[BoardEvent]]]) -> list[BoardEvent]:
    """Latest snapshot wins per (journey, station): it holds the most recent actual time."""
    latest: dict[tuple[str, str], BoardEvent] = {}
    for _, events in sorted(snapshots, key=lambda s: s[0]):
        for e in events:
            latest[(e.journey_id, e.eva)] = e
    return list(latest.values())


def plan_tickets(arrivals: list[BoardEvent], now: datetime, rng: random.Random) -> list[Ticket]:
    """Turn delayed arrivals into claims; more passengers claim on long, long-distance delays."""
    planned: list[Ticket] = []
    hubs = list(HUBS)
    for a in arrivals:
        delay = round(a.delay_min)
        if a.is_cancelled or a.planned_utc > now or delay < CLAIM_FROM_MIN:
            continue
        long_distance = (a.category or "") in LONG_DISTANCE
        if delay >= 60:
            n = rng.randint(2, 6) if long_distance else rng.randint(1, 3)
        else:
            n = 1 if rng.random() < 0.3 else 0
        for _ in range(n):
            price, travel_class = ticket_price(a.category or "", rng)
            # Some passengers round up; the silver layer compares this with the observed delay.
            reported = max(0, delay + rng.choice([0, 0, 0, 0, 5, 10, -5]))
            planned.append(
                Ticket(
                    journey_id=a.journey_id,
                    train_category=a.category or "UNKNOWN",
                    train_number=a.journey_number or "0",
                    from_eva=rng.choice([h for h in hubs if h != a.eva]),
                    to_eva=a.eva,
                    planned_arrival=a.planned_utc,
                    price_eur=price,
                    travel_class=travel_class,
                    reported_delay_min=reported,
                )
            )
    return planned


def already_claimed(
    conn: psycopg.Connection, journeys: set[tuple[str, str]]
) -> set[tuple[str, str]]:
    """Journeys at a station that already have tickets, so a re-run adds no duplicates."""
    rows = conn.execute("SELECT DISTINCT journey_id, to_eva FROM claims.ticket").fetchall()
    return {(r[0], r[1]) for r in rows} & journeys


def _customer(conn: psycopg.Connection, rng: random.Random) -> int:
    """Reuse a returning customer 30 % of the time, else create one."""
    if rng.random() < 0.3:
        row = conn.execute(
            "SELECT customer_id FROM claims.customer ORDER BY random() LIMIT 1"
        ).fetchone()
        if row:
            return int(row[0])
    first, last = rng.choice(FIRST), rng.choice(LAST)
    email = f"{first}.{last}.{rng.randrange(10**6)}@example.com".lower()
    row = conn.execute(
        "INSERT INTO claims.customer (full_name, email, iban, postcode) "
        "VALUES (%s, %s, %s, %s) ON CONFLICT (email) DO NOTHING RETURNING customer_id",
        (f"{first} {last}", email, iban_de(rng), f"{rng.randrange(1067, 99999):05d}"),
    ).fetchone()
    return int(row[0]) if row else _customer(conn, rng)


def insert_claims(conn: psycopg.Connection, tickets: list[Ticket], rng: random.Random) -> int:
    """Write tickets and their claims for journeys that have none yet; returns claims added."""
    keys = {(t.journey_id, t.to_eva) for t in tickets}
    done = already_claimed(conn, keys)
    added = 0
    for t in tickets:
        if (t.journey_id, t.to_eva) in done:
            continue
        ticket_id = conn.execute(
            "INSERT INTO claims.ticket (customer_id, journey_id, train_category, train_number, "
            "from_eva, to_eva, planned_arrival, price_eur, travel_class) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING ticket_id",
            (_customer(conn, rng), t.journey_id, t.train_category, t.train_number,
             t.from_eva, t.to_eva, t.planned_arrival, t.price_eur, t.travel_class),
        ).fetchone()  # fmt: skip
        assert ticket_id is not None  # noqa: S101 - RETURNING always yields a row
        conn.execute(
            "INSERT INTO claims.claim (ticket_id, reported_delay_min) VALUES (%s, %s)",
            (ticket_id[0], t.reported_delay_min),
        )
        added += 1
    return added


def advance(conn: psycopg.Connection, now: datetime, rng: random.Random) -> dict[str, int]:
    """Move older claims along, as the back office would between two runs."""
    counts = {"decided": 0, "paid": 0, "withdrawn": 0, "iban_changed": 0}
    open_claims = conn.execute(
        "SELECT c.claim_id, t.price_eur, c.reported_delay_min FROM claims.claim c "
        "JOIN claims.ticket t USING (ticket_id) "
        "WHERE c.status = 'submitted' AND c.submitted_at < %s",
        (now - timedelta(minutes=30),),
    ).fetchall()
    for claim_id, price, reported in open_claims:
        if rng.random() < 0.02:  # the passenger withdraws: a hard delete
            conn.execute("DELETE FROM claims.claim WHERE claim_id = %s", (claim_id,))
            counts["withdrawn"] += 1
            continue
        status, reason, amount = decide(Decimal(price), int(reported))
        conn.execute(
            "UPDATE claims.claim SET status = %s, reject_reason = %s, compensation_eur = %s, "
            "decided_at = %s WHERE claim_id = %s",
            (status, reason, amount, now, claim_id),
        )
        counts["decided"] += 1
    paid = conn.execute(
        "UPDATE claims.claim SET status = 'paid', paid_at = %s "
        "WHERE status = 'approved' AND decided_at < %s",
        (now, now - timedelta(minutes=30)),
    )
    counts["paid"] = paid.rowcount
    # A few customers change their bank account: history the gold layer must keep (SCD2).
    for (customer_id,) in conn.execute(
        "SELECT customer_id FROM claims.customer ORDER BY random() LIMIT 2"
    ).fetchall():
        if rng.random() < 0.5:
            conn.execute(
                "UPDATE claims.customer SET iban = %s WHERE customer_id = %s",
                (iban_de(rng), customer_id),
            )
            counts["iban_changed"] += 1
    return counts


def run(
    conn: psycopg.Connection,
    store: RawStore,
    now: datetime | None = None,
    hours: int = 6,
    seed: int | None = None,
) -> dict[str, int]:
    """One simulator run: new claims from recent arrivals, then move older claims along."""
    now = now or datetime.now(UTC)
    rng = random.Random(seed)  # noqa: S311 - simulation, not security
    snapshots = [
        (p, parse_board(store.read(p), "arrivals")) for p in snapshot_paths(store, now, hours)
    ]
    arrivals = latest_arrivals(snapshots)
    with conn.transaction():
        counts = advance(conn, now, rng)
        counts["new_claims"] = insert_claims(conn, plan_tickets(arrivals, now, rng), rng)
    counts["snapshots_read"] = len(snapshots)
    counts["arrivals_seen"] = len(arrivals)
    return counts
