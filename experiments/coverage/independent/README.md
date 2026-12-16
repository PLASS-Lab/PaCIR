# Excluding evaluation calls from the Switchboard index (Section S10.3)

Run from the repository root with Python 3.12. No external packages are needed.

```sh
python -B experiments/coverage/independent/verify.py
python -B experiments/coverage/independent/verify.py --output ../calls-excluded.json
```

The verifier reconstructs both diagnostic labels and both “Calls excluded”
rows of the telephone index table at K = 1. The same archived predictions
are scored twice. Each method's output array lists false SAFE, reference-risky,
false ALERT and reference-non-risky counts, in that order. The checks cover
denominators, agreement on the identities of the missed events, the number
of affected calls, and the distinction between an empty input and a deferral.

## Construction and limits

The original analysis excluded all 151 evaluation calls before building the
lookup index from 2,287 other calls. The 128 calls with at least two cues
contributed 803 positions. The first empty candidate set in a call and all
subsequent positions in that call were excluded from prediction scoring.
The three systems used withheld relations, with the Section S9 models,
calibration and cutoffs for the probabilistic methods (seed 1729, 1%
development targets).

For scoring reference A, the analysis added the reference speaker wherever
missing from the retrieved set. For B, it looked up each cue again using all
2,438 calls. For each reference, it intersected sets belonging to the same
speaker at every prefix. Only the sizes of these intersections and their
overlap are retained here. The two diagnostic references do not provide
feedback to any predictor.

Each prefix has one or two observed speaker blocks. With two blocks, a
candidate shared between them has no support in one block exactly when
the other block has only that candidate. This permits exact assignment
support counts from the three cardinalities alone. The verifier tests this
calculation against explicit assignments on a small universe, then checks
both scoring references even at the nine positions excluded from scoring.

The release starts at these numerical summaries and recorded predictions.
It does not reconstruct the raw lookup, speaker mapping, roster statistics
or trained predictors. Excluding calls still allows speakers to recur in
the index, so these results do not estimate risk for entirely new speakers.

## Numerical records

[events.json.gz](events.json.gz) contains a list of calls. Each call is a list
of ordered cue events. Each event is an array of the following five fields.

| Field | Encoding |
| --- | --- |
| Current speaker coverage | 0 present, 1 missing despite membership in the index roster, 2 outside the roster |
| Empty candidate set | 1 if the original retrieval returned no candidates, 0 otherwise |
| A | Sizes of the two speaker intersections and their overlap after restoration. A zero second size indicates only one speaker has appeared. |
| B | The corresponding three cardinalities for the full-index diagnostic. |
| Predictions | Three characters in PaCIR, FS+PF, Bayesian order. S SAFE, A ALERT, D DEFER, U abstention, E first empty input, B blocked after empty input. |

The data contain no words, source filenames, speaker IDs, or candidate IDs.
See [data attribution](../../../DATA_LICENSES.md) for the Switchboard source.
