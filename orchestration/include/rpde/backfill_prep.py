"""Prepare the metadata DB for ``make airflow-backfill`` (runs inside the scheduler container).

Works around Airflow 3.3.2 issue: clearing a finished run that still has an open
``DAGRUN_QUEUED_AT`` deadline fails with ``TypeError: unsupported type for timedelta
seconds component: dict`` (the stored interval is read as plain seconds; fixed in 3.4).
A backfill with ``--reprocess-behavior completed`` clears finished runs, so it hits this.

1. Delete open deadlines of finished runs: a finished run can no longer miss its
   deadline, so they only block the clear. Missed deadlines stay (the scheduler owns them).
2. Cancel backfills of the DAG that are open but have no runs: a failed ``backfill
   create`` leaves one behind, and Airflow allows only one open backfill per DAG.

Remove this module when the image moves to Airflow 3.4.
"""

from __future__ import annotations

import sys

from airflow.models import DagRun
from airflow.models.backfill import Backfill, BackfillDagRun
from airflow.models.deadline import Deadline
from airflow.utils import timezone
from airflow.utils.session import create_session
from airflow.utils.state import DagRunState
from sqlalchemy import delete, exists, select


def prepare(dag_id: str) -> tuple[int, int]:
    """Return (deadlines deleted, empty backfills cancelled) for ``dag_id``."""
    finished = select(DagRun.id).where(
        DagRun.dag_id == dag_id,
        DagRun.state.in_([DagRunState.SUCCESS, DagRunState.FAILED]),
    )
    with create_session() as session:
        deleted = session.execute(
            delete(Deadline)
            .where(Deadline.dagrun_id.in_(finished), ~Deadline.missed)
            .execution_options(synchronize_session=False)
        ).rowcount
        empty = session.scalars(
            select(Backfill).where(
                Backfill.dag_id == dag_id,
                Backfill.completed_at.is_(None),
                ~exists().where(BackfillDagRun.backfill_id == Backfill.id),
            )
        ).all()
        for backfill in empty:
            backfill.is_paused = True
            backfill.completed_at = timezone.utcnow()
    return deleted, len(empty)


if __name__ == "__main__":
    dag = sys.argv[1] if len(sys.argv) > 1 else "rpde_daily"
    deadlines, backfills = prepare(dag)
    print(
        f"{dag}: removed {deadlines} open deadline(s) of finished runs, "
        f"cancelled {backfills} empty backfill(s)"
    )
