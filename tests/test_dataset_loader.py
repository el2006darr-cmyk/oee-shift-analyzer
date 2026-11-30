from pathlib import Path

import pandas as pd
import pytest

from data_processing.dataset_loader import analyze_shift


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATASET_ROOT = PROJECT_ROOT / "dataset" / "teams"

SHIFT_IDS = [f"S{i:02d}" for i in range(1, 11)]


def get_dataset_dir(shift_id):
    if shift_id == "S01":
        return DATASET_ROOT / "basic" / "S01"

    return DATASET_ROOT / "advanced"


def get_shift_data(shift_id):
    folder = get_dataset_dir(shift_id)

    shifts = pd.read_csv(folder / "shifts.csv", encoding="utf-8-sig")
    shift_rows = shifts[shifts["shift_id"] == shift_id]

    assert len(shift_rows) == 1

    shift = shift_rows.iloc[0]
    machine_id = shift["machine_id"]

    def load_filtered(filename):
        df = pd.read_csv(folder / filename, encoding="utf-8-sig")
        return df[
            (df["machine_id"] == machine_id)
            & (df["shift_id"] == shift_id)
        ].copy()

    return shift, load_filtered


@pytest.fixture(scope="module", autouse=True)
def require_datasets():
    required_files = [
        DATASET_ROOT / "basic" / "S01" / "shifts.csv",
        DATASET_ROOT / "advanced" / "shifts.csv",
    ]

    if not all(path.is_file() for path in required_files):
        pytest.skip("Local datasets are required for these tests")


@pytest.mark.parametrize("shift_id", SHIFT_IDS)
def test_all_supported_shifts_load(shift_id):
    result = analyze_shift(shift_id)

    assert result["shift_id"] == shift_id
    assert result["machine_id"] in ["TPA-01", "TPA-02"]
    assert result["product"] in ["Корпус", "Крышка"]

    assert 0 <= result["metrics"]["oee"] <= 100
    assert len(result["downtime_events"]) == 2


@pytest.mark.parametrize("shift_id", SHIFT_IDS)
def test_production_metrics_match_csv(shift_id):
    result = analyze_shift(shift_id)
    shift, load = get_shift_data(shift_id)

    quality = load("quality.csv")
    cycles = load("cycles.csv")

    assert len(quality) == 1

    quality_row = quality.iloc[0]

    expected_total = int(quality_row["produced"])
    expected_rejected = int(quality_row["rejected"])

    assert result["production"]["total"] == expected_total
    assert result["production"]["rejected"] == expected_rejected
    assert result["production"]["good"] == (
        expected_total - expected_rejected
    )
    assert result["production"]["cycle_produced"] == int(
        cycles["produced"].sum()
    )
    assert result["production"]["target_good"] == int(
        shift["target_good"]
    )


@pytest.mark.parametrize("shift_id", SHIFT_IDS)
def test_state_durations_match_csv(shift_id):
    result = analyze_shift(shift_id)
    _, load = get_shift_data(shift_id)

    states = load("states.csv")

    states["duration_s"] = (
        pd.to_datetime(states["end"], utc=True)
        - pd.to_datetime(states["start"], utc=True)
    ).dt.total_seconds()

    expected = states.groupby("state")["duration_s"].sum().to_dict()

    for state in ["RUN", "STOP", "BREAK", "NO_SIGNAL"]:
        assert result["state_durations_seconds"][state] == pytest.approx(
            float(expected.get(state, 0))
        )


@pytest.mark.parametrize("shift_id", SHIFT_IDS)
def test_downtime_events_match_stop_intervals(shift_id):
    result = analyze_shift(shift_id)
    _, load = get_shift_data(shift_id)

    states = load("states.csv")
    stop_states = states[states["state"] == "STOP"]

    events = result["downtime_events"]

    assert len(events) == len(stop_states)

    expected_stop_seconds = (
        pd.to_datetime(stop_states["end"], utc=True)
        - pd.to_datetime(stop_states["start"], utc=True)
    ).dt.total_seconds().sum()

    actual_stop_seconds = sum(
        event["duration_minutes"] * 60
        for event in events
    )

    assert actual_stop_seconds == pytest.approx(expected_stop_seconds)

    for event in events:
        assert event["duration_minutes"] > 0
        assert event["end"] > event["start"]


def test_s01_has_full_data_coverage():
    result = analyze_shift("S01")
    assert result["data_source"] == "csv"

    coverage = result["data_coverage"]

    assert coverage["coverage_percent"] == 100.0
    assert coverage["missing_signal_seconds"] == 0
    assert result["warnings"] == []


def test_s10_has_partial_data_coverage_and_two_warnings():
    result = analyze_shift("S10")

    coverage = result["data_coverage"]

    assert coverage["coverage_percent"] == 77.78
    assert coverage["missing_signal_seconds"] == 6000

    assert len(result["warnings"]) == 2

    assert any(
        "Machine signal unavailable" in warning
        for warning in result["warnings"]
    )

    assert any(
        "Quality summary does not cover the whole shift" in warning
        for warning in result["warnings"]
    )


def test_unknown_shift_is_rejected():
    with pytest.raises(ValueError, match="Unsupported shift ID"):
        analyze_shift("S11")
