# Verdict tuning

Proposed: `{'T_go': 70, 'T_no': 50, 'floor': 1.5}` (train 30, holdout 16).
Selection on train only (agreement minus 3x false-GO). Trust the holdout row; if it is not better, do not adopt.

## train_before
agreement 43.3%, false-GO 0 []

| human \ predicted | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |
|---|---|---|---|---|
| GO | 1 | 3 | 0 | 5 |
| PIVOT | 1 | 5 | 1 | 1 |
| NO-GO | 0 | 1 | 4 | 3 |
| INSUFFICIENT_EVIDENCE | 0 | 2 | 0 | 3 |

## train_after
agreement 43.3%, false-GO 0 []

| human \ predicted | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |
|---|---|---|---|---|
| GO | 1 | 3 | 0 | 5 |
| PIVOT | 1 | 5 | 1 | 1 |
| NO-GO | 0 | 1 | 4 | 3 |
| INSUFFICIENT_EVIDENCE | 0 | 2 | 0 | 3 |

## holdout_before
agreement 31.2%, false-GO 0 []

| human \ predicted | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |
|---|---|---|---|---|
| GO | 0 | 1 | 1 | 3 |
| PIVOT | 1 | 1 | 0 | 1 |
| NO-GO | 0 | 3 | 2 | 1 |
| INSUFFICIENT_EVIDENCE | 0 | 0 | 0 | 2 |

## holdout_after
agreement 31.2%, false-GO 0 []

| human \ predicted | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |
|---|---|---|---|---|
| GO | 0 | 1 | 1 | 3 |
| PIVOT | 1 | 1 | 0 | 1 |
| NO-GO | 0 | 3 | 2 | 1 |
| INSUFFICIENT_EVIDENCE | 0 | 0 | 0 | 2 |

## config diff (NOT applied)

```diff
```

## Notes (after pipeline fixes, stub backend, 46 DRAFT labels)

- Eval agreement before pipeline fixes 32.6% (1 false-GO: `clear-nogo-1`), after 39.1% (0 false-GO). Tuning above is on the recorded
  scores AFTER the fixes: best train config is the current one (`T_go=70, T_no=50, floor=1.5`), so no threshold change is proposed.
  Do not move thresholds on 46 draft labels; the holdout (16 ideas) is far too small to support it.
- Pipeline fixes: relevance filter ignores generic words (tool, platform, ...); skill aliases (backend/frontend/ml/mobile) and no
  arbitrary default `python` skill; `interest_match` also reads evidence + best niche; `n_new_skills` includes stretch topics
  (cap 1 for startup, 2 for portfolio/course); `trend_growth` now uses the analyst's share-based slope; risk lexicon gained
  privacy/surveillance and fraud/deception; "face-recognition" style hyphens now match.
- Remaining disagreement is mostly the evidence gate (8 labelled-GO ideas have <2 platforms in this 3.3k-card corpus: dev-tool queries
  only hit hackernews) and thin-* ideas still retrieving loosely related cards. Both are corpus coverage, not threshold, problems.
- Labels for humans to re-review: `clear-go-6` (GO with almost no corpus evidence), `extra-1`/`extra-2` (GO on 1 source each),
  `border-1`, `border-5` (PIVOT, pipeline says GO), `same-b1`/`same-b2` (differ only by profile; confirm the intended profile effect).
