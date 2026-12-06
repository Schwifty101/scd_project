"""Tiny synthetic card corpus for tests and a dry run (NOT real data; meta marks corpus=synthetic)."""
from __future__ import annotations

import random

TOPICS = {
    "invoice": ["invoice", "billing", "freelancer", "pdf", "payment"], "recipe": ["recipe", "meal", "grocery", "cooking"],
    "fitness": ["workout", "gym", "fitness", "tracker"], "study": ["study", "flashcards", "exam", "notes", "students"],
    "github": ["github", "pull", "review", "code", "developer"], "travel": ["travel", "itinerary", "flight", "trip"],
    "budget": ["budget", "expense", "money", "spending"], "email": ["email", "inbox", "newsletter", "unsubscribe"],
}


def synthetic_cards(n_products_per_topic=14, n_complaints_per_topic=14, seed=0) -> list[dict]:
    rng = random.Random(seed)
    cards, i = [], 0
    for topic, words in TOPICS.items():
        for kind, n in (("product", n_products_per_topic), ("complaint", n_complaints_per_topic)):
            for _ in range(n):
                i += 1
                w = rng.sample(words, min(3, len(words)))
                if kind == "product":
                    name, summary = f"{topic.title()}Tool{i}", f"A {' '.join(w)} app that helps people manage {topic} tasks"
                else:
                    name, summary = f"Complaint {i}", f"I am frustrated: {' '.join(w)} is slow and confusing, there is no good {topic} tool"
                cards.append({"id": f"s{i}", "name": name, "summary": summary, "kind": kind, "source": rng.choice(["reddit", "hackernews", "github", "producthunt"]),
                              "url": f"https://example.com/{i}", "published_at": f"2026-{rng.randint(1, 11):02d}-{rng.randint(1, 28):02d}",
                              "problem": "", "text": summary})
    return cards
