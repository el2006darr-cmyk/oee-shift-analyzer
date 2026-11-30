from pathlib import Path

import pandas as pd

from data_processing.csv_schema import CSV_COLUMNS
from data_processing.oee_calculator import calculate_oee
from data_processing.postgres_shifts import load_imported_shift


DATASET_ROOT = (
    Path(__file__).resolve().parents[1]
    / "dataset"
    / "teams"
)

ADVANCED_SHIFTS = {
    f"S{i:02d}" for i in range(2, 11)
}


def get_dataset_dir(shift_id: str) -> Path:
    if shift_id == "S01":
        dataset_dir = DATASET_ROOT / "basic" / "S01"
    elif shift_id in ADVANCED_SHIFTS:
        dataset_dir = DATASET_ROOT / "advanced"
    else:
        raise ValueError(
            f"Unsupported shift ID: {shift_id}. "
            "Supported shifts: S01-S10"
        )

    if not dataset_dir.is_dir():
        raise FileNotFoundError(
            f"Dataset directory not found: {dataset_dir}"
        )

    return dataset_dir


def load_csv(filename: str, dataset_dir: Path) -> pd.DataFrame:
    path = dataset_dir / filename

    if not path.exists():
        raise FileNotFoundError(f"Dataset file not found: {path}")

    return pd.read_csv(path, encoding="utf-8-sig")

def analyze_shift(shift_id: str = "S01") -> dict:
    imported = load_imported_shift(shift_id)
    if imported is None:
        directory = get_dataset_dir(shift_id)
        tables = {name: load_csv(f"{name}.csv", directory) for name in CSV_COLUMNS}
    else:
        tables = {
            name: pd.DataFrame(imported[name], columns=columns)
            for name, columns in CSV_COLUMNS.items()
        }
    result = analyze_tables(shift_id, tables)
    result["data_source"] = "csv" if imported is None else "postgresql"
    return result


def analyze_tables(shift_id: str, tables: dict) -> dict:
    shifts = tables["shifts"]
    # Find the requested shift
    shift_rows = shifts[shifts["shift_id"] == shift_id]

    if len(shift_rows) != 1:
        raise ValueError(f"Expected exactly one shift: {shift_id}")

    shift = shift_rows.iloc[0]
    machine_id = shift["machine_id"]

    # Filter records by machine_id AND shift_id
    def filter_shift(df):
        return df[
            (df["machine_id"] == machine_id)
            & (df["shift_id"] == shift_id)
        ].copy()

    states = filter_shift(tables["states"])
    cycles = filter_shift(tables["cycles"])
    messages = filter_shift(tables["messages"])
    notes = filter_shift(tables["notes"])
    quality = filter_shift(tables["quality"])

    if len(quality) != 1:
        raise ValueError("Expected exactly one quality summary")

    # Parse timestamps into timezone-aware values
    for column in ["start", "end"]:
        states[column] = pd.to_datetime(
            states[column], utc=True, format="ISO8601"
        )

    messages["time"] = pd.to_datetime(
        messages["time"], utc=True, format="ISO8601"
    )

    for column in ["start", "end"]:
        notes[column] = pd.to_datetime(
            notes[column], utc=True, format="ISO8601"
        )

    # Calculate duration of every machine state
    states["duration_s"] = (
        states["end"] - states["start"]
    ).dt.total_seconds()

    if (states["duration_s"] < 0).any():
        raise ValueError("Invalid state interval")

    state_seconds = (
        states.groupby("state")["duration_s"]
        .sum()
        .to_dict()
    )

    operating_seconds = float(state_seconds.get("RUN", 0))
    stop_seconds = float(state_seconds.get("STOP", 0))
    break_seconds = float(state_seconds.get("BREAK", 0))
    no_signal_seconds = float(state_seconds.get("NO_SIGNAL", 0))

    # Production and quality information
    quality_row = quality.iloc[0]

    total_produced = int(quality_row["produced"])
    rejected = int(quality_row["rejected"])
    good_count = total_produced - rejected

    if good_count < 0:
        raise ValueError("Rejected count exceeds total production")

    # Ideal cycle time per individual product
    ideal_cycle_time = (
        float(shift["ideal_cycle_s"])
        / int(shift["active_cavities"])
    )

    planned_seconds = float(shift["planned_seconds"])

    # Calculate OEE
    metrics = calculate_oee(
        planned_time=planned_seconds,
        operating_time=operating_seconds,
        total_count=total_produced,
        good_count=good_count,
        ideal_cycle_time=ideal_cycle_time
    )

    # Compare cycle production with quality summary
    cycle_produced = int(cycles["produced"].sum())

    warnings = []

    if no_signal_seconds > 0:
        warnings.append(
            f"Machine signal unavailable for "
            f"{no_signal_seconds / 60:.1f} minutes. "
            "Interpret availability and OEE with caution."
        )

    if cycle_produced != total_produced:
        warnings.append(
            "Cycle production does not match quality summary"
        )

    if quality_row["scope"] != "whole_shift":
        warnings.append(
            "Quality summary does not cover the whole shift"
        )

    # Match messages and supervisor notes to STOP intervals
    downtime_events = []

    stop_rows = states[states["state"] == "STOP"].sort_values("start")

    for _, stop in stop_rows.iterrows():
        stop_start = stop["start"]
        stop_end = stop["end"]

        related_messages = messages[
            (messages["time"] >= stop_start)
            & (messages["time"] < stop_end)
        ]

        related_notes = notes[
            (notes["start"] < stop_end)
            & (notes["end"] > stop_start)
        ]

        duration_minutes = (
            stop_end - stop_start
        ).total_seconds() / 60

        downtime_events.append({
            "start": stop_start.isoformat(),
            "end": stop_end.isoformat(),
            "duration_minutes": round(duration_minutes, 2),
            "messages": related_messages["message"].tolist(),
            "notes": related_notes["comment"].tolist()
        })

    observed_seconds = operating_seconds + stop_seconds

    data_coverage_percent = round(
        min(observed_seconds / planned_seconds, 1.0) * 100,
        2
    )

    return {
        "machine_id": machine_id,
        "shift_id": shift_id,
        "product": shift["product"],
        "shift_start": shift["start"],
        "shift_end": shift["end"],
        "planned_seconds": planned_seconds,
        "operating_seconds": operating_seconds,
        "data_coverage": {
            "observed_seconds": observed_seconds,
            "missing_signal_seconds": no_signal_seconds,
            "coverage_percent": data_coverage_percent
        },
        "state_durations_seconds": {
            "RUN": operating_seconds,
            "STOP": stop_seconds,
            "BREAK": break_seconds,
            "NO_SIGNAL": no_signal_seconds
        },
        "production": {
            "total": total_produced,
            "rejected": rejected,
            "good": good_count,
            "cycle_produced": cycle_produced,
            "target_good": int(shift["target_good"])
        },
        "metrics": metrics,
        "downtime_events": downtime_events,
        "warnings": warnings
    }
