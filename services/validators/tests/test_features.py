

def test_skill_match_aliases():
    from src.features import skill_match
    assert skill_match(["javascript"], ["python", "React"]) == 1.0
    assert skill_match(["ml", "mobile"], ["python"]) == 0.0


def test_relevant_drops_unrelated_evidence():
    from idea_common.schemas import Evidence
    from src.features import relevant
    mk = lambda q: Evidence(evidence_id="c#c0", card_id="c", quote=q, source="hn", url="http://x")
    idea = "Quantum-entangled sock sorting marketplace for left-handed Antarctic penguin accountants"
    assert relevant(idea, [mk("Ask HN: buy a physical security key or wait for post-quantum versions?")]) == []
    idea2 = "A browser extension that summarizes long GitHub pull requests for code reviewers"
    assert len(relevant(idea2, [mk("GitHub pull requests review tool for code reviewers")])) == 1


def test_learning_features_spread():
    from idea_common.schemas import Evidence, Profile
    from src.features import interest_match, stretch
    ev = [Evidence(evidence_id="a#c0", card_id="a", quote="education course platform", url="u", source="hn", kind="product")]
    assert interest_match(["education", "gaming"], "a quiz tool", ev) == 0.25  # half credit for evidence, none for gaming
    assert interest_match(["quiz"], "a quiz tool", ev) == 1.0 and interest_match([], "x", ev) == 0.0
    assert interest_match(["nlp"], "x", [], {"name": "NLP & AI: models"}) == 0.5
    llm_idea = "an llm agent that trains a model with embedding search"
    assert stretch(llm_idea, Profile(skills=["python"], goal="portfolio")) == 2
    assert stretch(llm_idea, Profile(skills=["python"], goal="startup")) == 1
    assert stretch(llm_idea, Profile(skills=["llm", "agent", "train", "embedding"], goal="portfolio")) == 0
