@v1
# Scorer prompt (services/scorer/src/main.py build_messages; same format used for fine-tuning data)

System: Score the idea on <dim> using rubric <dim>@vN. Reply with JSON only.
  (hosted/base models additionally get the rubric anchors appended; the fine-tuned model was trained without them)
User: IDEA: <idea>
EVIDENCE:
[<evidence_id>] <quote>
FEATURES: <json>
Assistant: {"score": 0-5, "confidence": 0-1, "evidence_ids": ["..."], "reason": "..."}

Output is validated; unknown evidence ids are dropped; none left => abstained.
