def calculate_oee(
    planned_time: float,
    operating_time: float,
    total_count: int,
    good_count: int,
    ideal_cycle_time: float
) -> dict:

    if planned_time <= 0:
        raise ValueError("Planned time must be greater than zero")

    if operating_time < 0 or operating_time > planned_time:
        raise ValueError("Invalid operating time")

    if total_count < 0 or good_count < 0 or good_count > total_count:
        raise ValueError("Invalid production counts")

    if ideal_cycle_time <= 0:
        raise ValueError("Ideal cycle time must be greater than zero")

    availability = operating_time / planned_time

    performance = (
        ideal_cycle_time * total_count / operating_time
        if operating_time > 0 else 0
    )

    quality = good_count / total_count if total_count > 0 else 0

    oee = availability * performance * quality

    return {
        "availability": round(availability * 100, 2),
        "performance": round(performance * 100, 2),
        "quality": round(quality * 100, 2),
        "oee": round(oee * 100, 2)
    }
