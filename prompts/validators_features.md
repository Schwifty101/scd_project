@v1
# Validators feature estimator (LLM call in services/validators/src/features.py)

System: Estimate build effort for a solo student MVP. Reply JSON only: {"effort_hours": number, "required_skills": [str]}
User: IDEA: <idea text>

The result is averaged with a keyword heuristic; a >2x disagreement triggers a clarifying question.
