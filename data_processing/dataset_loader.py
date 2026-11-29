from pathlib import Path

import pandas as pd

from data_processing.oee_calculator import calculate_oee


DATASET_DIR = (
    Path(__file__).resolve().parents[1]
    / "dataset"
    / "teams"
    / "basic"
    / "S01"
)


def load_csv(filename: str) -> pd.DataFrame:
    path = DATASET_DIR / filename

    if not path.exists():
        raise FileNotFoundError(f"Dataset file not found: {path}")

    return pd.read_csv(path, encoding="utf-8-sig")


def analyze_shift(shift_id: str = "S01") -> dict:
    # Load all seven CSV files
    shifts = load_csv("shifts.csv")
    states = load_csv("states.csv")
    cycles = load_csv("cycles.csv")
    messages = load_csv("messages.csv")
    notes = load_csv("notes.csv")
    quality = load_csv("quality.csv")
    planned_breaks = load_csv("planned_breaks.csv")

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

    states = filter_shift(states)
    cycles = filter_shift(cycles)
    messages = filter_shift(messages)
    notes = filter_shift(notes)
    quality = filter_shift(quality)
    planned_breaks = filter_shift(planned_breaks)

    if len(quality) != 1:
        raise ValueError("Expected exactly one quality summary")

    # Parse timestamps into timezone-aware values
    for column in ["start", "end"]:
        states[column] = pd.to_datetime(
            states[column], utc=True
        )

    messages["time"] = pd.to_datetime(
        messages["time"], utc=True
    )

    for column in ["start", "end"]:
        notes[column] = pd.to_datetime(
            notes[column], utc=True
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

    stop_rows = states[states["state"] == "STOP"]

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

    return {
        "machine_id": machine_id,
        "shift_id": shift_id,
        "product": shift["product"],
        "shift_start": shift["start"],
        "shift_end": shift["end"],
        "planned_seconds": planned_seconds,
        "operating_seconds": operating_seconds,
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
