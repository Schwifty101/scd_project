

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
