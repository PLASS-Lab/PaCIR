# Bayesian assignment baseline (Sections S9.1–S9.3)

This exploratory model assigns each cue to one of its candidates. Every
assignment induces a partition. Its risk uses the minimum number of supported
identifiers across blocks after considering *all* injective assignments of
that partition. Counting only the sampled assignments in a particle would
change the event being scored.

## Verify the recorded results

From the repository root with Python 3.12 (standard library):

```sh
python -B experiments/probabilistic/bayes/verify.py
```

The default check compares exact calculations with a separate Cartesian
enumeration on small fixtures (799 feasible partitions), recomputes a six-cue
checkpoint in each public domain and checks the calibration and decisions
for both archived seeds at K = 1, 3 and 5. There are 45,294 public events
per K. The default check reads the long-prefix scores from the shared
`../scores*.csv.gz` tables. See below to recompute them.

## Rerun all public windows

The filter source is the original C# implementation. Build it outside the
repository. The following PowerShell commands use the Windows .NET Framework
4 x64 compiler. Supply an unused output filename.

```powershell
$bayes = 'experiments/probabilistic/bayes'
$exe = Join-Path $env:TEMP 'pacir-bayes-smc.exe'
$csv = Join-Path $env:TEMP 'pacir-bayes-frozen.csv'
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /optimize+ /platform:x64 "/out:$exe" "$bayes/bayes_smc.cs"
python -B "$bayes/verify.py" --exe $exe
python -B "$bayes/rerun.py" --exe $exe --output $csv
python -B "$bayes/verify.py" --rerun $csv
```

The first command after compilation checks two seeded filters on each of
four public windows. The full rerun recomputes the fitted concentration
parameters and all held-out scores and decisions for 2,234 windows. It
uses the original pooled event-calibration coefficients and thresholds.
The final check compares both seeds, including raw and calibrated scores
(absolute tolerance 1e-12) and exact verdict strings. Floating-point
differences across runtimes can affect samples near a resampling boundary.
Resource or subprocess failures stop the rerun. The reported primary runs
had no such failures. This script does not reproduce timing measurements.

### Calibration and sensitivity options

- Add `--refit` to `rerun.py` with a new CSV path to fit event calibration
  and decision thresholds from the four public domains alone, using separate
  calibration and policy roles. This is a different analysis. The original
  fitted parameters in `../evaluation.json` pooled five domains. CallHome
  inputs are withheld, so refitting the original pooled model from public
  inputs alone is not possible.
- Add `--particles 16384` with a new CSV path to increase the particle count.
  Omitting `--refit` keeps the original calibration and thresholds fixed.
  `verify.py --rerun` expects the primary 4,096-particle frozen run only.
- Use `--workers 1` for serial execution. A filter starts from the same
  saved stream state regardless of process scheduling.

## Implementation and inputs

- `exact.py` computes assignment counts by subtracting all strictly coarser
  patterns and removes identifiers reserved by tight Hall sets. The weight
  of a partition is its injective count times the product of rising
  factorials of eta, one per block. The code uses integer-scaled weights.
  The production rerun uses exact results through cue six. The enumerator
  also supports cues seven and eight for numerical checks.
- `rerun.py` reads `data/inputs.json.gz` and `../fs/splits.csv`. Each
  domain and fold minimizes mean reference-partition negative log probability
  at the last prefix through cue six on fitting windows. The grid is
  0.001, 0.01, 0.1, 1 and 10. Ties prefer the value closest to 1 on a log
  scale, then the smaller value. `policy.json` records these fitted eta
  values for public domains. Reference labels for each event start at
  index 1. Fitting and scoring use separate roles within each fold.
- `bayes_smc.cs` runs 4,096 particles from cue one, with estimates retained
  from cue seven onward. Each candidate has proposal weight equal to its
  earlier assignment count plus eta. Systematic resampling follows scoring
  when effective sample size falls below half the particle count.
  `streams.csv` provides the original 64-bit initial states for public
  windows, selected eta values and seeds 1729 and 2718. These are decimal
  integers and must retain all digits. Candidate IDs are densely remapped
  in sorted order within each window.
- `../fs/calibration.py` implements the shared monotone logistic transform
  and two-cutoff policy. The output CSV reports the primary 1% development
  targets. These targets do not guarantee held-out error rates. Columns
  without a seed prefix use seed 1729 and `seed2_` denotes 2718.
  `checkpoints.json` holds the cue-six exact scores and final seeded filter
  scores for one window per public domain.
