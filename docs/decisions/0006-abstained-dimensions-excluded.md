# 0006: Abstained dimensions are excluded from the score, not scored as 0

Status: Accepted (engine m11@v2)

Context: A scorer abstains (`abstained=true`, confidence 0) when it has no evidence ids for a dimension. The first engine
version took the score of an abstained dimension as 0 and still counted its weight. With real data, `learning` and `risk`
often abstain, so a good idea lost up to 30 points of the weighted total only because a dimension had no evidence, and the
floor rule (any core dimension below 1.5 forces PIVOT) could fire on a dimension nobody had measured. The offline eval
showed many drafts landing in PIVOT/NO-GO for this reason.

Decision: "No evidence" means unknown, not bad. In `services/verdict/src/engine.py` abstained dimensions get weight 0, the
remaining weights are renormalised to 100, and they are skipped by the floor and by "weakest dimension". Guards:
- fewer than `min_scored_dims` (4, in `config/verdict.yaml`) scored dimensions -> INSUFFICIENT_EVIDENCE;
- their confidence of 0 still lowers overall confidence, so a verdict built on gaps tends to fall under `min_confidence`;
- the verdict lists the excluded dimensions in `gate_reasons.abstained`.

Consequences: scores of ideas with gaps are comparable to fully scored ones and no longer punished for missing data;
the cost is that a verdict can rest on four dimensions only, which the guard and the confidence term make visible.
Agreement against the DRAFT labels is 39.1% with false-GO 0 after this change (see report section 6).
