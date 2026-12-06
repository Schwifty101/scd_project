import os

import pytest

import harness


def _corpus(path):
    srv, uri, d = harness.start_pg()
    os.environ["DATABASE_URL"] = uri
    cards = harness.load_jsonl(path)
    harness.load_corpus(cards)
    return cards, (srv, d)


@pytest.fixture(scope="session")
def fixture_corpus():
    cards, (srv, d) = _corpus(harness.FIXTURE)
    yield cards
    harness.stop_pg(srv, d)


@pytest.fixture
def snapshot_corpus():
    if not harness.SNAPSHOT.exists():
        pytest.skip("data/cards_snapshot.jsonl absent")
    cards, (srv, d) = _corpus(harness.SNAPSHOT)
    yield cards
    harness.stop_pg(srv, d)
