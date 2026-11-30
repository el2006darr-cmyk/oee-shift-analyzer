from argparse import ArgumentParser
from collections import Counter
from csv import DictReader
from pathlib import Path

from ai_module.downtime_classifier import CATEGORIES, classify_downtime_event


def main():
    parser = ArgumentParser(description="Evaluate the downtime classifier against labeled event pairs.")
    parser.add_argument(
        "dataset", nargs="?", type=Path,
        default=Path(__file__).with_name("demonstration_evaluation.csv"),
    )
    path = parser.parse_args().dataset
    with path.open(encoding="utf-8-sig", newline="") as file:
        cases = list(DictReader(file))
    confusion = Counter()
    reviews = Counter()
    for case in cases:
        prediction = classify_downtime_event({
            "messages": [case["machine_note"]],
            "notes": [case["supervisor_note"]],
        })
        if case["category"]:
            confusion[case["category"], prediction["category"]] += 1
        reviews[case["requires_review"] == "1", prediction["requires_review"]] += 1

    correct = sum(confusion[category, category] for category in CATEGORIES)
    count = confusion.total()
    if not count:
        parser.error("the evaluation dataset must include categorized cases")
    print(f"Category accuracy: {correct}/{count} ({correct / count:.1%})")
    print("Category | Actual | Predicted | Correct | F1")
    f1_scores = []
    for category in CATEGORIES:
        actual = sum(confusion[category, item] for item in CATEGORIES)
        predicted = sum(confusion[item, category] for item in CATEGORIES)
        hits = confusion[category, category]
        f1 = 2 * hits / (actual + predicted) if actual + predicted else 0.0
        f1_scores.append(f1)
        print(f"{category} | {actual} | {predicted} | {hits} | {f1:.3f}")
    print(f"Macro F1: {sum(f1_scores) / len(f1_scores):.3f}")
    needs_review = reviews[True, True] + reviews[True, False]
    print(f"Correctly flagged for review: {reviews[True, True]}/{needs_review}")
    print(f"Unnecessary reviews: {reviews[False, True]}/{reviews[False, True] + reviews[False, False]}")


if __name__ == "__main__":
    main()
