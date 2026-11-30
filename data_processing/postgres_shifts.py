from os import getenv


class ShiftStoreUnavailable(RuntimeError):
    pass


CREATE_SHIFTS = """
    CREATE TABLE IF NOT EXISTS oee_imported_shifts (
        shift_id text PRIMARY KEY,
        machine_id text NOT NULL,
        starts_at timestamptz NOT NULL,
        payload jsonb NOT NULL,
        UNIQUE (machine_id, starts_at)
    )
"""


def load_imported_shift(shift_id):
    dsn = getenv("OEE_DATABASE_URL")
    if not dsn:
        return None

    import psycopg

    try:
        with psycopg.connect(dsn, connect_timeout=5) as connection:
            row = connection.execute(
                "SELECT payload FROM oee_imported_shifts WHERE shift_id = %s",
                (shift_id,),
            ).fetchone()
    except (psycopg.OperationalError, psycopg.errors.UndefinedTable) as exc:
        raise ShiftStoreUnavailable("Shift database unavailable") from exc
    return row[0] if row else None


def import_batches(dsn, batches):
    import psycopg
    from psycopg.types.json import Jsonb

    inserted = skipped = 0
    with psycopg.connect(dsn, connect_timeout=5) as connection:
        # Serialize concurrent schema initialization. The lock ends with this transaction.
        connection.execute("SELECT pg_advisory_xact_lock(541289401)")
        connection.execute(CREATE_SHIFTS)
        for batch in batches:
            for shift_id, tables in batch.items():
                shift = tables["shifts"][0]
                payload = Jsonb(tables)
                result = connection.execute(
                    """
                    INSERT INTO oee_imported_shifts (shift_id, machine_id, starts_at, payload)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    RETURNING shift_id
                    """,
                    (shift_id, shift["machine_id"], shift["start"], payload),
                ).fetchone()
                if result:
                    inserted += 1
                    continue

                previous = connection.execute(
                    "SELECT payload = %s FROM oee_imported_shifts WHERE shift_id = %s",
                    (payload, shift_id),
                ).fetchone()
                if previous != (True,):
                    raise ValueError(f"{shift_id}: conflicting shift ID or machine and start time")
                skipped += 1
    return inserted, skipped
