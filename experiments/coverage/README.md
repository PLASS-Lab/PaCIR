# Input errors and candidate coverage

Use Python 3.12 from the repository root.

```sh
python -B experiments/coverage/verify.py
python -B experiments/coverage/verify.py --sat examples
python -B experiments/coverage/verify.py --sat all
python -B experiments/coverage/independent/verify.py
```

The basic checks use the standard library. Both optional SAT runs use the dependencies in the root requirements file.

## S10.1. Combined perturbations

The checker pairs the omission in the [single-error records](../input_errors/README.md) with each recorded relation reversal in that window. The event evaluated is the later of the first exposure positions. All four conditions use the same event and the original risk label. There are 3,942 window/direction pairs, of which 3,867 are public. The optional SAT run reconstructs both changes simultaneously and checks the first joint exposure for sample pairs or all public pairs. It does not repeat the original process limits or time measurements.

`joint.json.gz` contains archived verdict sequences keyed by public ID and reversal direction. S, A, D, I, U and N encode SAFE, ALERT, DEFER, INCONSISTENT, UNKNOWN and the unobserved suffix. Output rows give the first five counts, false SAFE, risky, false ALERT and non-risky counts. Follow-up rows give errors unique to the combined intervention at first joint exposure, pairs with any later or concurrent error, and pairs with error before the first inconsistency.

## S10.2. Graded omissions and S10.3. Source utterance excluded

For the 128 public Switchboard windows the verifier regenerates the 552 designs, including the original input and the fixed source-exclusion scenario. For each replicate and public window, the sampling key is SHA-256 of `matched-v1|rep|id|t` with one-based replicate and position. It checks the first empty set and matches each retained prefix and omission mask to archived verdicts. It recomputes the evaluable denominators and pools counts before calculating the rates.

- `dependent.csv` identifies the 313 Switchboard positions affected by excluding the originating utterance from its own lookup.
- `switchboard.json.gz` records three verdict strings (PaCIR, FS+PF, Bayesian) by window and `length/mask`. Length excludes the first empty set and all later cues. Bit 0 represents the first retained cue. B denotes abstention.
- `callhome_aggregates.json` supplies only grouped counts for restricted windows. Graded totals are pooled across draws within a method and condition, in the order risky, non-risky, decided, false SAFE, false ALERT.
- `targets.json` lists expected results. The graded rows give mean evaluable risky events, mean excluded events and three rates per method (false SAFE, false ALERT, decisions). The source exclusion rows give the two error numerators and denominators.

The graded and source-exclusion checks use archived model decisions. They do not repeat extraction, recover original speakers or retrain the models. Restricted examples cannot be replayed individually. For the separate evaluation-call exclusion test and the A/B scoring rules see [independent](independent/README.md). See [data terms](../../DATA_LICENSES.md).
