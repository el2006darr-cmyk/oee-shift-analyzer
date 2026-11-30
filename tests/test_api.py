from copy import deepcopy

from fastapi.testclient import TestClient

from backend.app import main


client = TestClient(main.app)

EVENT_START = "2026-11-01T04:40:00+00:00"


def sample_event():
    return {
        "start": EVENT_START,
        "end": "2026-11-01T05:10:00+00:00",
        "duration_minutes": 30,
        "messages": ["Зафиксировано падение давления в контуре"],
        "notes": ["Устранили течь, после проверки запустились."]
    }


def sample_analysis():
    return {
        "machine_id": "TPA-01",
        "shift_id": "S01",
        "downtime_events": [sample_event()]
    }


def test_root_endpoint():
    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Анализ производственной смены" in response.text


def test_health_endpoint():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_calculate_oee_endpoint():
    response = client.post(
        "/api/oee/calculate",
        json={
            "planned_time": 27000,
            "operating_time": 24000,
            "total_count": 1440,
            "good_count": 1368,
            "ideal_cycle_time": 15
        }
    )

    assert response.status_code == 200
    assert response.json() == {
        "availability": 88.89,
        "performance": 90.0,
        "quality": 95.0,
        "oee": 76.0
    }


def test_analysis_preserves_ai_classification_and_applies_correction(
    monkeypatch
):
    monkeypatch.setattr(
        main,
        "analyze_shift",
        lambda shift_id: deepcopy(sample_analysis())
    )

    monkeypatch.setattr(
        main,
        "get_corrections",
        lambda shift_id: [
            {
                "event_start": EVENT_START,
                "original_category": "breakdown",
                "corrected_category": "other",
                "comment": "Supervisor correction"
            }
        ]
    )

    response = client.get("/api/shifts/S01/analysis")

    assert response.status_code == 200

    event = response.json()["downtime_events"][0]

    assert event["classification"]["category"] == "breakdown"
    assert event["final_category"] == "other"
    assert event["supervisor_correction"]["corrected_category"] == "other"

    assert response.json()["downtime_by_cause"] == {
        "other": 30
    }


def test_create_correction(monkeypatch):
    saved_data = {}

    monkeypatch.setattr(
        main,
        "analyze_shift",
        lambda shift_id: deepcopy(sample_analysis())
    )

    def fake_save_correction(**kwargs):
        saved_data.update(kwargs)

    monkeypatch.setattr(main, "save_correction", fake_save_correction)

    response = client.post(
        "/api/shifts/S01/corrections",
        json={
            "event_start": EVENT_START,
            "corrected_category": "other",
            "comment": "Supervisor confirmed the correction."
        }
    )

    assert response.status_code == 200
    assert response.json()["original_category"] == "breakdown"
    assert response.json()["corrected_category"] == "other"

    assert saved_data["shift_id"] == "S01"
    assert saved_data["event_start"] == EVENT_START
    assert saved_data["original_category"] == "breakdown"
    assert saved_data["corrected_category"] == "other"


def test_create_correction_returns_404_for_unknown_event(monkeypatch):
    monkeypatch.setattr(
        main,
        "analyze_shift",
        lambda shift_id: {
            "downtime_events": []
        }
    )

    response = client.post(
        "/api/shifts/S01/corrections",
        json={
            "event_start": EVENT_START,
            "corrected_category": "other",
            "comment": ""
        }
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Downtime event not found"


def test_list_corrections(monkeypatch):
    corrections = [
        {
            "event_start": EVENT_START,
            "original_category": "breakdown",
            "corrected_category": "other",
            "comment": "Supervisor correction"
        }
    ]

    monkeypatch.setattr(
        main,
        "get_corrections",
        lambda shift_id: corrections
    )

    response = client.get("/api/shifts/S01/corrections")

    assert response.status_code == 200
    assert response.json()["shift_id"] == "S01"
    assert response.json()["corrections"] == corrections


def test_analysis_returns_404_when_shift_is_missing(monkeypatch):
    def missing_shift(shift_id):
        raise FileNotFoundError("Shift not found")

    monkeypatch.setattr(main, "analyze_shift", missing_shift)

    response = client.get("/api/shifts/UNKNOWN/analysis")

    assert response.status_code == 404
    assert response.json()["detail"] == "Shift not found"
