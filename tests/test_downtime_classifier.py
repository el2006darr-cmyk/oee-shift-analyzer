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
    assert 0.55 <= result["confidence"] <= 1.0
    assert result["requires_review"] is False
    assert "падение давления" in result["explanation"]
    assert "Устранили течь" in result["explanation"]
    assert "давлен" in result["matched_keywords"]
    assert "теч" in result["matched_keywords"]


def test_classifies_overheating_and_thermocouple_replacement():
    result = classify_downtime_event({
        "messages": ["Аварийный останов: перегрев зоны 3"],
        "notes": ["Меняли термопару, прогрели цилиндр"],
    })

    assert result["category"] == "breakdown"
    assert result["requires_review"] is False
    assert "Станок: «Аварийный останов: перегрев зоны 3»" in result["explanation"]
    assert "Мастер: «Меняли термопару, прогрели цилиндр»" in result["explanation"]


def test_classifies_waiting_for_materials():
    event = {
        "messages": ["Нижний уровень в бункере"],
        "notes": ["Гранулу подвезли только к концу остановки."]
    }

    result = classify_downtime_event(event)

    assert result["category"] == "waiting_for_materials"
    assert result["category_name"] == "Ожидание сырья"
    assert 0.55 <= result["confidence"] <= 1.0
    assert result["requires_review"] is False


def test_classifies_changeover():
    event = {
        "messages": ["Проведена переналадка оборудования"],
        "notes": []
    }

    result = classify_downtime_event(event)

    assert result["category"] == "changeover"
    assert result["category_name"] == "Переналадка"
    assert 0.55 <= result["confidence"] <= 1.0


def test_classifies_unknown_event_as_other():
    event = {
        "messages": ["Остановка по неизвестной причине"],
        "notes": []
    }

    result = classify_downtime_event(event)

    assert result["category"] == "other"
    assert result["category_name"] == "Другое"
    assert result["confidence"] == 0.0
    assert result["requires_review"] is True


def test_requires_review_when_categories_conflict():
    event = {
        "messages": ["Падение давления, обнаружена течь и требуется ремонт"],
        "notes": ["В бункере закончилась гранула."]
    }

    result = classify_downtime_event(event)

    assert result["category"] in {"breakdown", "waiting_for_materials"}
    assert result["requires_review"] is True
    assert "Поломка" in result["explanation"]
    assert "Ожидание сырья" in result["explanation"]


def test_normal_pressure_does_not_conflict_with_material_shortage():
    result = classify_downtime_event({
        "messages": ["Давление в норме"],
        "notes": ["Ждали сырьё"],
    })

    assert result["category"] == "waiting_for_materials"
    assert result["requires_review"] is False
    assert "Ждали сырьё" in result["explanation"]


@pytest.mark.parametrize(("messages", "notes"), [
    (["Измерения в пределах нормы"], ["Комментарий к остановке отсутствует"]),
    (["Станок поставили на паузу"], ["Причину уточнить не удалось"]),
    ([], ["Ожидали распоряжения начальника участка"]),
])
def test_abstains_when_records_do_not_support_a_cause(messages, notes):
    result = classify_downtime_event({"messages": messages, "notes": notes})
    assert result["category"] == "other"
    assert result["requires_review"] is True
    assert result["confidence"] == 0.0
    assert "Уточните причину" in result["explanation"]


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
