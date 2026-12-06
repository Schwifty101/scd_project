# 0003 The verdict engine is code; the LLM never decides

Status: accepted

**Context:** Go / Maybe / No-Go must be reproducible, explainable and testable.

**Decision:** LLM agents only gather evidence and score dimensions against rubrics (with evidence ids; no evidence -> abstain). The `verdict` service is pure code: gates -> weighted score -> confidence -> thresholds (T_go 70, T_no 50) -> sensitivity -> what-if, driven by `config/verdict.yaml` and versioned rubrics. Every verdict records config + rubric versions.

**Consequences:** same input + same scores => same verdict (unit-testable, cacheable key includes config version); a challenged claim changes the verdict only through explicit engine inputs (`objections`); the LLM cannot be prompt-injected into a verdict; thresholds are changed by PR to a config file, not by prompt edits.
**Trade-off:** less flexible than free-form LLM judgement; accepted for auditability.
