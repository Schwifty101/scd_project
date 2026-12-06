import pytest
import yaml

from idea_common.schemas import DIMENSIONS


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    for d in DIMENSIONS:  # tiny fixture rubrics: do not depend on the real rubrics/ dir
        (tmp_path / f"{d}.yaml").write_text(yaml.safe_dump({"dimension": d, "version": "t1", "scale": "0-5", "anchors": {0: "bad", 5: "good"}}))
    monkeypatch.setenv("RUBRICS_DIR", str(tmp_path))
    monkeypatch.setenv("KB_URL", "http://kb")
    monkeypatch.setenv("SCORER_URL", "http://scorer")
    monkeypatch.setenv("LLM_BACKEND", "stub")
    monkeypatch.delenv("AGENTOPS_URL", raising=False)
