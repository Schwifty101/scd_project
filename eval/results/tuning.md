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
