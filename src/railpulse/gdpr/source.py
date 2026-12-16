"""Erasure and retention in the claims database (the "on-prem" source system).

The customer row is anonymised, not deleted: tickets and claims stay for the backlog and
payout analyses (they say nothing about a person once the customer is anonymous), and the
database's ON DELETE CASCADE would otherwise remove them. The UPDATE writes one new CDC
row with the anonymised state; every older CDC row of the customer is deleted, because
those rows still hold the name, e-mail and IBAN.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import psycopg

ERASED_DOMAIN = "erased.invalid"  # .invalid can never be a real e-mail domain (RFC 2606)
RETENTION_YEARS = 3  # regular limitation period for claims, §195 BGB (Löschkonzept)


def anonymise_customer(conn: psycopg.Connection, customer_id: int) -> int:
    """Anonymise one customer and drop its older CDC rows; returns the change id to keep.

    Idempotent: an already anonymised customer is left as it is.
    """
    with conn.transaction():
        row = conn.execute(
            "SELECT email FROM claims.customer WHERE customer_id = %s FOR UPDATE", (customer_id,)
        ).fetchone()
        if row is None:
            raise LookupError(f"customer {customer_id} not found in the claims database")
        if not str(row[0]).endswith(f"@{ERASED_DOMAIN}"):
            conn.execute(
                "UPDATE claims.customer SET full_name = 'erased', email = %s, "
                "iban = 'erased', postcode = '00000' WHERE customer_id = %s",
                (f"customer-{customer_id}@{ERASED_DOMAIN}", customer_id),
            )
        keep = conn.execute(
            "SELECT max(change_id) FROM claims.change_log "
            "WHERE table_name = 'customer' AND pk = %s",
            (customer_id,),
        ).fetchone()
        keep_from = int(keep[0]) if keep and keep[0] is not None else 0
        conn.execute(
            "DELETE FROM claims.change_log "
            "WHERE table_name = 'customer' AND pk = %s AND change_id < %s",
            (customer_id, keep_from),
        )
    return keep_from


def expired_customers(
    conn: psycopg.Connection, now: datetime, years: int = RETENTION_YEARS
) -> list[int]:
    """Customers with no activity for ``years`` and no open claim, not yet anonymised."""
    cutoff = now - timedelta(days=365 * years)
    rows = conn.execute(
        """
        SELECT c.customer_id
        FROM claims.customer AS c
        LEFT JOIN claims.ticket AS t ON t.customer_id = c.customer_id
        LEFT JOIN claims.claim AS cl ON cl.ticket_id = t.ticket_id
        WHERE c.email NOT LIKE %s
        GROUP BY c.customer_id
        HAVING greatest(max(c.updated_at), max(t.updated_at), max(cl.updated_at)) < %s
           AND NOT coalesce(bool_or(cl.status IN ('submitted', 'approved')), false)
        ORDER BY c.customer_id
        """,
        (f"%@{ERASED_DOMAIN}", cutoff),
    ).fetchall()
    return [int(r[0]) for r in rows]
