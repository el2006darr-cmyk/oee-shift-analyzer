from collections import Counter
from csv import DictReader
from functools import lru_cache
from math import exp, log, sqrt
from pathlib import Path
import re


def features(text):
    words = re.findall(r"[^\W\d_]+", text.casefold().replace("ё", "е"))
    return {
        f"^{word}$"[index:index + size]
        for word in words
        for size in (3, 4)
        for index in range(len(word) + 3 - size)
    }


class DowntimeTextModel:
    """Multinomial naïve Bayes with Laplace smoothing and binary input features."""

    def __init__(self, examples):
        counts = {}
        documents = Counter()
        self.vocabulary = set()
        self.examples = {}
        for category, text in examples:
            tokens = features(text)
            counts.setdefault(category, Counter()).update(tokens)
            self.examples.setdefault(category, []).append(tokens)
            documents[category] += 1
            self.vocabulary.update(tokens)

        self.weights = {}
        for category, counter in counts.items():
            denominator = sum(counter.values()) + len(self.vocabulary)
            self.weights[category] = (
                log(documents[category] / documents.total()),
                -log(denominator),
                {token: log(count + 1) for token, count in counter.items()},
            )

    def predict(self, text):
        tokens = sorted(features(text) & self.vocabulary)
        if len(tokens) < 3:
            return []

        scores = {
            category: prior + unseen * len(tokens)
            + sum(weights.get(token, 0.0) for token in tokens)
            for category, (prior, unseen, weights) in self.weights.items()
        }
        highest = max(scores.values())
        # Correlated character features can make raw Bayes scores overly sharp.
        probabilities = {
            category: exp((score - highest) / 3)
            for category, score in scores.items()
        }
        total = sum(probabilities.values())
        return sorted(
            ((category, score / total) for category, score in probabilities.items()),
            key=lambda item: item[1],
            reverse=True,
        )

    def support(self, text, category):
        tokens = features(text)
        if not tokens:
            return 0.0
        return max(
            len(tokens & example) / sqrt(len(tokens) * len(example))
            for example in self.examples[category]
        )


@lru_cache(maxsize=1)
def load_model():
    path = Path(__file__).with_name("training_phrases.csv")
    with path.open(encoding="utf-8-sig", newline="") as file:
        return DowntimeTextModel((row["category"], row["text"]) for row in DictReader(file))
