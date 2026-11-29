import pytest

from data_processing.oee_calculator import calculate_oee


def test_calculate_oee_with_s01_data():
    result = calculate_oee(
        planned_time=27000,
        operating_time=24000,
        total_count=1440,
        good_count=1368,
        ideal_cycle_time=15
    )

    assert result == {
        "availability": 88.89,
        "performance": 90.0,
        "quality": 95.0,
        "oee": 76.0
    }


def test_calculate_oee_with_zero_operating_time():
    result = calculate_oee(
        planned_time=100,
        operating_time=0,
        total_count=0,
        good_count=0,
        ideal_cycle_time=15
    )

    assert result == {
        "availability": 0.0,
        "performance": 0,
        "quality": 0,
        "oee": 0
    }


def test_calculate_oee_with_zero_production():
    result = calculate_oee(
        planned_time=100,
        operating_time=80,
        total_count=0,
        good_count=0,
        ideal_cycle_time=15
    )

    assert result == {
        "availability": 80.0,
        "performance": 0.0,
        "quality": 0,
        "oee": 0
    }


@pytest.mark.parametrize(
    "arguments, error_message",
    [
        (
            (0, 80, 100, 90, 15),
            "Planned time must be greater than zero"
        ),
        (
            (100, -1, 100, 90, 15),
            "Invalid operating time"
        ),
        (
            (100, 101, 100, 90, 15),
            "Invalid operating time"
        ),
        (
            (100, 80, -1, 0, 15),
            "Invalid production counts"
        ),
        (
            (100, 80, 100, -1, 15),
            "Invalid production counts"
        ),
        (
            (100, 80, 100, 101, 15),
            "Invalid production counts"
        ),
        (
            (100, 80, 100, 90, 0),
            "Ideal cycle time must be greater than zero"
        )
    ]
)
def test_calculate_oee_rejects_invalid_input(arguments, error_message):
    with pytest.raises(ValueError, match=error_message):
        calculate_oee(*arguments)
