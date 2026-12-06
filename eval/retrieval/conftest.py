import os

import pytest

import harness


@pytest.fixture(scope="session")
def fixture_corpus():
    srv, uri, d = harness.start_pg()
    os.environ["DATABASE_URL"] = uri
    cards = harness.load_jsonl(harness.FIXTURE)
    harness.load_corpus(cards)
    yield cards
    harness.stop_pg(srv, d)
