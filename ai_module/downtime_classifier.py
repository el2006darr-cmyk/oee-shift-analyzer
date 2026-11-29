import re


CATEGORIES = {
    "breakdown": "Поломка",
    "changeover": "Переналадка",
    "waiting_for_materials": "Ожидание сырья",
    "other": "Другое"
}


KEYWORDS = {
    "breakdown": [
        "давлен", "теч", "полом", "неисправ",
        "авари", "ремонт", "ошибк", "сбой"
    ],
    "changeover": [
        "переналад", "смена изделия", "смена форм",
        "настройк", "перестро"
    ],
    "waiting_for_materials": [
        "бункер", "гранул", "сырь", "материал",
        "подвез", "поставк", "законч"
    ]
}


def classify_downtime_event(event: dict) -> dict:
    messages = event.get("messages", [])
    notes = event.get("notes", [])

    evidence = messages + notes
    text = " ".join(evidence).lower()

    scores = {
        category: 0
        for category in CATEGORIES
    }

    matched_keywords = {
        category: []
        for category in CATEGORIES
    }

    # Search for category-related keywords
    for category, keywords in KEYWORDS.items():
        for keyword in keywords:
            if keyword in text:
                scores[category] += 1
                matched_keywords[category].append(keyword)

    # Select the category with the highest score
    best_category = max(scores, key=scores.get)
    best_score = scores[best_category]

    if best_score == 0:
        best_category = "other"
        confidence = 0.40
    else:
        total_matches = sum(scores.values())
        confidence = min(
            0.95,
            0.60 + 0.10 * best_score
        )

    # Select the category with the highest score
    best_category = max(scores, key=scores.get)
    best_score = scores[best_category]

    has_conflicting_evidence = sum(
        score > 0 for score in scores.values()
    ) > 1

    if best_score == 0:
        best_category = "other"
        confidence = 0.40
    else:
        confidence = min(
            0.95,
            0.60 + 0.10 * best_score
        )

        # Reduce confidence if multiple categories have evidence
        if has_conflicting_evidence:
            confidence = max(0.50, confidence - 0.15)

    explanation = {
        "breakdown": "Обнаружены признаки неисправности оборудования или ремонта.",
        "changeover": "Обнаружены признаки переналадки или смены изделия.",
        "waiting_for_materials": "Обнаружены признаки нехватки или ожидания сырья.",
        "other": "Недостаточно признаков для определения конкретной причины."
    }

    return {
        "category": best_category,
        "category_name": CATEGORIES[best_category],
        "confidence": round(confidence, 2),
        "explanation": explanation[best_category],
        "evidence": evidence,
        "matched_keywords": matched_keywords[best_category],
        "requires_review": confidence < 0.70 or has_conflicting_evidence
    }
