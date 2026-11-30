import re
from ai_module.text_model import load_model


CATEGORIES = {
    "breakdown": "Поломка",
    "changeover": "Переналадка",
    "waiting_for_materials": "Ожидание сырья",
    "other": "Другое",
}

# Retain the existing diagnostic field separately from model scoring.
KEYWORDS = {
    "breakdown": (
        "давлен", "теч", "полом", "неисправ", "авари", "ремонт", "ошибк", "сбой"
    ),
    "changeover": (
        "переналад", "смена изделия", "смена форм", "настройк", "перестро"
    ),
    "waiting_for_materials": (
        "бункер", "гранул", "сырь", "материал", "подвез", "поставк", "законч"
    ),
}

MIN_SCORE = 0.60
REVIEW_SCORE = 0.75
MIN_SUPPORT = 0.24
REVIEW_SUPPORT = 0.34


def classify_downtime_event(event: dict) -> dict:
    messages = event.get("messages") or []
    notes = event.get("notes") or []
    evidence = [line for line in (*messages, *notes) if isinstance(line, str) and line.strip()]
    candidates = {}
    model = load_model()

    for source, lines in (("Станок", messages), ("Мастер", notes)):
        for line in lines:
            if not isinstance(line, str):
                continue
            for phrase in re.split(r"[.!?;\n]+", line):
                scores = model.predict(phrase)
                if not scores:
                    continue
                category, score = scores[0]
                if category == "other" or score < MIN_SCORE:
                    continue
                # A large Bayes score on unfamiliar wording can still be a poor match.
                support = model.support(phrase, category)
                if support < MIN_SUPPORT or support <= model.support(phrase, "other"):
                    continue
                sources = candidates.setdefault(category, {})
                previous_score, previous_support, _ = sources.get(source, (0.0, 0.0, ""))
                if (support, score) > (previous_support, previous_score):
                    sources[source] = (score, support, phrase.strip())

    category_scores = {
        category: max(score for score, _, _ in sources.values())
        for category, sources in candidates.items()
    }
    category = max(category_scores, key=category_scores.get, default="other")
    score = category_scores.get(category, 0.0)
    conflict = len(candidates) > 1
    winning_sources = candidates.get(category, {})
    weak_single_source = len(winning_sources) == 1 and all(
        support < REVIEW_SUPPORT for _, support, _ in winning_sources.values()
    )
    explanation = "Недостаточно признаков. Уточните причину остановки."
    if candidates:
        reasons = []
        for item, sources in candidates.items():
            excerpts = ", ".join(f"{source}: «{phrase}»" for source, (_, _, phrase) in sources.items())
            reasons.append(f"{CATEGORIES[item]}. {excerpts}.")
        explanation = " ".join(reasons)
        if conflict:
            explanation = "Есть разные признаки возможной причины. " + explanation

    text = " ".join(evidence).lower().replace("ё", "е")
    return {
        "category": category,
        "category_name": CATEGORIES[category],
        "confidence": round(score, 2),
        "explanation": explanation,
        "evidence": evidence,
        "matched_keywords": [word for word in KEYWORDS.get(category, ()) if word in text],
        "requires_review": conflict or score < REVIEW_SCORE or weak_single_source,
    }
