# Verdict tuning

Proposed: `{'T_go': 60, 'T_no': 50, 'floor': 1.5}` (train 30, holdout 16).
Selection on train only (agreement minus 3x false-GO). Trust the holdout row; if it is not better, do not adopt.

## train_before
agreement 40.0%, false-GO 0 []

| human \ predicted | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |
|---|---|---|---|---|
| GO | 1 | 3 | 1 | 4 |
| PIVOT | 0 | 3 | 1 | 4 |
| NO-GO | 0 | 2 | 5 | 1 |
| INSUFFICIENT_EVIDENCE | 0 | 2 | 0 | 3 |

## train_after
agreement 43.3%, false-GO 0 []

| human \ predicted | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |
|---|---|---|---|---|
| GO | 2 | 2 | 1 | 4 |
| PIVOT | 0 | 3 | 1 | 4 |
| NO-GO | 0 | 2 | 5 | 1 |
| INSUFFICIENT_EVIDENCE | 0 | 2 | 0 | 3 |

## holdout_before
agreement 18.8%, false-GO 1 ['clear-nogo-1']

| human \ predicted | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |
|---|---|---|---|---|
| GO | 0 | 3 | 2 | 0 |
| PIVOT | 1 | 0 | 1 | 1 |
| NO-GO | 1 | 1 | 3 | 1 |
| INSUFFICIENT_EVIDENCE | 0 | 2 | 0 | 0 |

## holdout_after
agreement 18.8%, false-GO 1 ['clear-nogo-1']

| human \ predicted | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |
|---|---|---|---|---|
| GO | 0 | 3 | 2 | 0 |
| PIVOT | 1 | 0 | 1 | 1 |
| NO-GO | 1 | 1 | 3 | 1 |
| INSUFFICIENT_EVIDENCE | 0 | 2 | 0 | 0 |

## config diff (NOT applied)

```diff
--- current
+++ proposed
@@ -1,5 +1,5 @@
 thresholds:
-  T_go: 70
+  T_go: 60
   T_no: 50
   floor: 1.5
   min_confidence: 0.5
```

## Notes (integration run, local stack, LLM_BACKEND=stub)

- Labels in `eval/labelled_ideas.jsonl` are a DRAFT written by Claude, not ground truth: every number is illustrative.
- Real confusion matrix BEFORE tuning: see `eval_*.md` (46 ideas, offline engine over recorded validators output):
  agreement 32.6%, false-GO 1 (`clear-nogo-1`). All four labels are predicted (stub scores derive from KB evidence + features).
- Recommendation: DO NOT adopt T_go=60 blindly. It gains 3 pts on train (40.0% -> 43.3%) and nothing on holdout (18.8% both);
  keep `T_go=70, T_no=50, floor=1.5` until labels are re-done by two humans. Thresholds are not the bottleneck; disagreement
  comes from (a) the evidence gate (>=3 sources AND >=2 platforms) mapping thinly-covered but relevant ideas to INSUFFICIENT_EVIDENCE,
  (b) stub `learning` almost always 0 and `demand_pain` low, (c) `thin-*` ideas still finding 3-9 loosely related sources.
  Lever worth trying: softer evidence gate (>=2 platforms OR >=5 sources).
