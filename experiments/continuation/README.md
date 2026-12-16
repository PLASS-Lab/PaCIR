# IRC window sensitivity and identifier omission

From the repository root with Python 3.12:

```sh
python -B experiments/continuation/verify.py
python -B experiments/continuation/verify.py --output ../continuation-results.json
```

Each command checks Supplementary Table S19a and the follow-up paragraph
“What changed after identifier omission” in Section S8 at K = 1. A mismatch
raises an error. The first command needs only the standard library and files in
this checkout. The second also saves the reconstructed cells and counts.

## S7.7. IRC

The verifier groups the same 903 cue positions by user-message rank within
each file. It retains partial final windows, skips windows without cues and
holds the candidate index and DLA predictions fixed. It recomputes reference
risk and DLA feasibility and risk by matching at each prefix, then uses the
saved PaCIR verdicts. An absent DLA label makes that prefix unevaluable.
A complete DLA partition without a valid assignment is infeasible.

- **Panel A** uses lengths 40, 50, 60, 70 and 100. Each row of `S19a_A` lists
  windows, reference-risky events, changes in reference risk relative to 60,
  PaCIR decisions, changes in PaCIR verdict relative to 60, DLA errors and the
  number of feasible DLA predictions. Changes at length 60 are coded as zero.
- **Panel B** compares each adjacent pair of nonempty 60-message windows with
  the current window alone. Each row of `S19a_B` lists evaluable boundaries,
  boundaries with no preceding signal, new onsets when previous cues are
  retained, unchanged onsets after reset, delayed onsets and onsets absent
  through the end of the current window. Both histories must be evaluable.
  The 21 evaluable DLA boundaries form a subset of the 71 used for the other
  signals. The code also checks both examples in S7.7 and the separate
  persistence counts. Positions are relative to the start of each 500-message
  slice, so message 66 in the release corresponds to source line 1066.

To recompute all 480 PaCIR tasks (409 single windows and 71 adjacent pairs),
install the repository requirements and choose a positive worker count:

```sh
python -B experiments/continuation/verify.py --sat-workers 2
```

This compares every fresh SAT verdict with the recorded one. It keeps the
11 unused candidate slots from the IRC construction. The replay does not
recreate the original external wall-time and memory limits or measure speed.
No language model is called.

### Data

The original 60-message supports, message types, reference and predicted
labels come from [the main IRC file](../../data/irc.json.gz).
The separate [local IRC file](irc.json.gz) contains four derived records:

| Key | Meaning |
| --- | --- |
| `alignment` | Each array maps the original window-local candidate integers to integers shared only within the same test file. This allows set intersection across the original boundaries. Unused candidates are omitted. |
| `traces` | PaCIR verdicts in cue order (A, D, S for ALERT, DEFER, SAFE), keyed by file, length and zero-based window number. For `join`, the number denotes the right window. |
| `training` | One sequence per training file, in annotated user-message order. Zero denotes no cue. Positive integers identify threads within that file. The training check includes windows without cues. The output rows give the number of windows with repeated cues from a thread and the number of windows examined. |
| `later_histogram` | Triples of candidate count, number of other same-file candidates first satisfying all required terms later, and frequency. The verifier checks the candidate-size margins and recomputes the counts 429 and 32 from this recorded histogram. |

The histogram preserves no terms or text. Its construction from raw mentions
and the original cue extraction are outside the replay. The counts describe
candidate availability and do not measure changes in online alert timing.
For the original IRC dataset attribution and terms, see [Data licenses](../../DATA_LICENSES.md).

## S8. Identifier omission

The verifier reads [public inputs](../../data/inputs.json.gz) and the original
[intervention records](../input_errors/public_runs.json.gz). For each of
2,234 windows, it fixes the reference partition at the first affected prefix,
checks its original risk, removes the recorded identifier, and recomputes
feasibility and risk. Forcing an edge and matching the remaining blocks tests
whether the candidate can participate in a valid assignment. Two supported
identifiers per block suffice to establish non-risk at K = 1.

All 13 false SAFE verdicts are in the public inputs. For each one, the verifier
enumerates partitions compatible with relations created at even positions
through first exposure. It verifies that the reference block intersection
became empty while every individual cue retained candidates, and that the
admissible alternatives form a nonempty set containing no risky partition.

`S8` and [the recorded CallHome contributions](callhome_counts.json) use rows
of original risk (0 or 1), reference status after omission, archived PaCIR
verdict and count. Only aggregate counts are supplied for 64 restricted
windows. Their margins are checked against the earlier [aggregate file](../input_errors/callhome_aggregates.json).
Their individual candidate assignments cannot be recomputed from this release.
The original PaCIR intervention verdicts can be replayed on public data using
the [input-error experiment](../input_errors/README.md).
