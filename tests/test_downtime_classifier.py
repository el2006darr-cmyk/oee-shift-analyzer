import pytest

from ai_module.downtime_classifier import classify_downtime_event


def test_classifies_breakdown():
    event = {
        "messages": ["Зафиксировано падение давления в контуре"],
        "notes": ["Устранили течь, после проверки запустились."]
    }

    result = classify_downtime_event(event)

    assert result["category"] == "breakdown"
    assert result["category_name"] == "Поломка"
    assert result["confidence"] == 0.8
    assert result["requires_review"] is False
    assert "давлен" in result["matched_keywords"]
    assert "теч" in result["matched_keywords"]


def test_classifies_waiting_for_materials():
    event = {
        "messages": ["Нижний уровень в бункере"],
        "notes": ["Гранулу подвезли только к концу остановки."]
    }

    result = classify_downtime_event(event)

    assert result["category"] == "waiting_for_materials"
    assert result["category_name"] == "Ожидание сырья"
    assert result["confidence"] == 0.9
    assert result["requires_review"] is False


def test_classifies_changeover():
    event = {
        "messages": ["Проведена переналадка оборудования"],
        "notes": []
    }

    result = classify_downtime_event(event)

    assert result["category"] == "changeover"
    assert result["category_name"] == "Переналадка"
    assert result["confidence"] == 0.7


def test_classifies_unknown_event_as_other():
    event = {
        "messages": ["Остановка по неизвестной причине"],
        "notes": []
    }

    result = classify_downtime_event(event)

    assert result["category"] == "other"
    assert result["category_name"] == "Другое"
    assert result["confidence"] == 0.4
    assert result["requires_review"] is True


def test_requires_review_when_categories_conflict():
    event = {
        "messages": ["Падение давления, обнаружена течь и требуется ремонт"],
        "notes": ["В бункере закончилась гранула."]
    }

    result = classify_downtime_event(event)

    assert result["category"] == "breakdown"
    assert result["confidence"] == 0.75
    assert result["requires_review"] is True


def test_preserves_evidence():
    event = {
        "messages": ["Проблема с бункером"],
        "notes": ["Ожидание поставки."]
    }

    result = classify_downtime_event(event)

    assert result["evidence"] == [
        "Проблема с бункером",
        "Ожидание поставки."
    ]


@pytest.mark.parametrize(
    "event",
    [
        {},
        {"messages": [], "notes": []},
        {"messages": ["Неизвестное событие"]}
    ]
)
def test_handles_events_without_classification_keywords(event):
    result = classify_downtime_event(event)

    assert result["category"] == "other"
    assert result["requires_review"] is True
