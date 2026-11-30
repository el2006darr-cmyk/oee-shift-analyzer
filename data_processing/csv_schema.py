from collections import defaultdict
from csv import DictReader, Error as CsvError
from datetime import datetime, timezone
from math import isfinite
from re import fullmatch


TABLE_FIELDS = {
    "shifts": "product start end planned_seconds ideal_cycle_s active_cavities target_good",
    "states": "record_id start end state",
    "cycles": "cycle_no end duration_s produced",
    "messages": "record_id time message",
    "notes": "record_id start end comment",
    "quality": "scope produced rejected",
    "planned_breaks": "start end",
}
CSV_COLUMNS = {
    table: ("machine_id", "shift_id", *fields.split())
    for table, fields in TABLE_FIELDS.items()
}
ROW_KEYS = {
    "shifts": (),
    "quality": (),
    "states": ("record_id",),
    "cycles": ("cycle_no",),
    "messages": ("record_id",),
    "notes": ("record_id",),
    "planned_breaks": ("start",),
}
TIME_FIELDS = {"start", "end", "time"}
POSITIVE_INT_FIELDS = {"active_cavities", "cycle_no"}
COUNT_FIELDS = {"target_good", "produced", "rejected"}
POSITIVE_FLOAT_FIELDS = {"planned_seconds", "ideal_cycle_s", "duration_s"}
CHOICES = {
    "state": {"RUN", "STOP", "BREAK", "NO_SIGNAL"},
    "scope": {"whole_shift", "observed_cycles_only"},
}


def parse_field(column, raw):
    value = raw.strip()
    if not value and column in {"message", "comment"}:
        return value
    if not value or "\x00" in value:
        raise ValueError(f"{column}: expected non-empty text without null characters")
    if column in {"machine_id", "shift_id"} and not fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", value):
        raise ValueError(f"{column}: expected an identifier of up to 80 characters")
    if column in TIME_FIELDS:
        date = datetime.fromisoformat(value)
        if date.utcoffset() is None:
            raise ValueError(f"{column}: expected an ISO timestamp with time zone")
        return date.astimezone(timezone.utc).isoformat(timespec="microseconds")
    if column in POSITIVE_INT_FIELDS | COUNT_FIELDS:
        number = int(value)
        minimum = int(column in POSITIVE_INT_FIELDS)
        if number < minimum or number > 2**63 - 1:
            raise ValueError(f"{column}: expected an integer >= {minimum} within bigint range")
        return number
    if column in POSITIVE_FLOAT_FIELDS:
        number = float(value)
        if not isfinite(number) or number <= 0:
            raise ValueError(f"{column}: expected a finite positive number")
        return number
    if column in CHOICES and value not in CHOICES[column]:
        raise ValueError(f"{column}: unsupported value {value!r}")
    return value


def read_table(directory, table):
    path = directory / f"{table}.csv"
    columns = CSV_COLUMNS[table]
    groups = defaultdict(dict)
    line = 1
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = DictReader(file, strict=True)
            fields = reader.fieldnames or []
            if len(fields) != len(columns) or set(fields) != set(columns):
                raise ValueError(f"expected columns: {', '.join(columns)}")
            for record in reader:
                line = reader.line_num
                if None in record or any(record[column] is None for column in columns):
                    raise ValueError("wrong number of fields")
                row = {column: parse_field(column, record[column]) for column in columns}
                # A shift ID is global because it is the key in the public API.
                key = tuple(row[column] for column in ROW_KEYS[table])
                items = groups[row["shift_id"]]
                if key in items and items[key] != row:
                    raise ValueError(f"conflicting duplicate in shift {row['shift_id']!r}: {key!r}")
                items[key] = row
    except (OSError, ValueError, OverflowError, CsvError) as exc:
        raise ValueError(f"{path}:{line}: {exc}") from exc
    return {
        shift_id: [items[key] for key in sorted(items)]
        for shift_id, items in groups.items()
    }


def validate_shift(shift_id, tables):
    shift = tables["shifts"][0]
    start, end = shift["start"], shift["end"]
    elapsed = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
    if elapsed <= 0 or shift["planned_seconds"] > elapsed:
        raise ValueError(f"{shift_id}: invalid shift dates or planned duration")
    if not tables["quality"] or not tables["states"]:
        raise ValueError(f"{shift_id}: quality and machine states are required")
    quality = tables["quality"][0]
    if quality["rejected"] > quality["produced"]:
        raise ValueError(f"{shift_id}: rejected count exceeds total production")
    for table, rows in tables.items():
        for row in rows:
            if row["machine_id"] != shift["machine_id"]:
                raise ValueError(f"{shift_id}/{table}: machine does not match shifts.csv")
            if any(not start <= row[column] <= end for column in TIME_FIELDS & row.keys()):
                raise ValueError(f"{shift_id}/{table}: timestamp outside the shift")
            if table != "shifts" and "start" in row and row["start"] >= row["end"]:
                raise ValueError(f"{shift_id}/{table}: interval end must be after its start")
    for table in ("states", "planned_breaks"):
        intervals = sorted((row["start"], row["end"]) for row in tables[table])
        if any(first[1] > second[0] for first, second in zip(intervals, intervals[1:])):
            raise ValueError(f"{shift_id}/{table}: overlapping intervals")
    operating = sum(
        (datetime.fromisoformat(row["end"]) - datetime.fromisoformat(row["start"])).total_seconds()
        for row in tables["states"] if row["state"] == "RUN"
    )
    if operating > shift["planned_seconds"]:
        raise ValueError(f"{shift_id}: operating time exceeds planned time")


def read_shift_batch(directory):
    grouped = {table: read_table(directory, table) for table in CSV_COLUMNS}
    shifts = grouped["shifts"]
    if not shifts:
        raise ValueError(f"{directory}: shifts.csv has no shifts")
    for table, rows in grouped.items():
        if unknown := rows.keys() - shifts.keys():
            raise ValueError(f"{directory}/{table}.csv: unknown shift IDs: {', '.join(sorted(unknown))}")
    batch = {}
    for shift_id in sorted(shifts):
        tables = {table: rows.get(shift_id, []) for table, rows in grouped.items()}
        validate_shift(shift_id, tables)
        batch[shift_id] = tables
    return batch
