# FS+PF reproduction (Supplementary Section S9)

Run from the repository root with Python 3.12 and the standard library.

```sh
python -B experiments/probabilistic/fs/verify.py
python -B experiments/probabilistic/fs/replay.py --workers 4
python -B experiments/probabilistic/fs/replay.py --refit --workers 4
```

The quick check tests assignment support against exhaustive enumeration, checks
the split and recomputes all 24 public domain-by-fold FS fits. It also reruns
both seeds on one eight-or-more-cue window per public domain, so the check
covers exact summation and the particle stage. The final checks compare the
pair diagnostic to Section S9.2 and the event calibration and decision
parameters to [the shared settings](../evaluation.json).

The second command recomputes the **public part of the reported evaluation**.
It uses 2,234 windows (45,294 cue positions), both random streams and all
three K values, with relations withheld. It fits FS scores on each fold's
public fitting data and uses the recorded temperatures, calibration
coefficients and policy cutoffs. At K = 1 and the 1% development targets the
public subset yields 32,498 decisions, 78 false SAFE and 113 false ALERT.
The program checks the public totals for each K against `checks.json`.
The paper includes another 64 CallHome windows (260 positions). See the
[parent directory](../) for aggregation across all five domains.

The third command runs a **four-domain refit**. It reselects temperature,
refits event and diagnostic pair calibration, and chooses decision cutoffs
using only publicly available windows. These estimates can differ from the
published ones because development originally included CallHome. Neither
replay reconstructs restricted inputs. Both replays raise errors on failed
inference and do not reproduce the original time or memory measurements.

## Split and model records

- [splits.csv](splits.csv) fixes the source-based splits in Section S9.1 for
  public window IDs in [inputs.json.gz](../../../data/inputs.json.gz). The six
  characters in `roles` correspond to folds 0 through 5. F fits pair scores,
  T tunes temperature, C calibrates, P selects the policy, E evaluates and
  a dash excludes a window. The `outer` column records the unique E fold.
- [components.csv](components.csv) gives anonymous source component
  labels for checking disjointness within each fold. An ATT&CK window uses
  two endpoints. Other windows repeat their joined component in both columns.
  The check verifies the supplied memberships. It cannot reconstruct the
  original source-to-component mapping from the public inputs.
- [streams.csv](streams.csv) holds the per-window 64-bit integers passed to
  Python's `random.Random` for runs 1729 and 2718. This preserves the exact
  streams after replacing the original window names with public IDs.
- [models.json](models.json) stores the frozen temperature, public FS
  log-odds tables, pooled event and pair calibration coefficients and
  development cutoffs. [checks.json](checks.json) stores public checks and
  the restricted domain's **aggregate** contribution to the pair diagnostic
  (counts, total squared error and signed probability residuals by bin).
  The verifier combines residuals before taking absolute values for ECE.

## Computation

[replay.py](replay.py) counts each within-window pair once and estimates
16 smoothed same-versus-different log odds per domain on F. T minimizes
the K = 1 Brier score over temperatures 2, 1 and 4 in this tie order.
[pf.py](pf.py) enumerates through cue six and then propagates 1,024
particles using assignment-supported extensions. It scores before
resampling whenever effective sample size drops below 512. Only the
candidate sets, model parameters and random streams enter inference.

[calibration.py](calibration.py) fits nondecreasing logistic calibration on
C and maximizes decisions on P subject to separate empirical false SAFE
and false ALERT bounds. It implements the tie order of Section S9.3.
The separate diagnostic logistic fit over comparable pairs never enters
the filter. Disjoint pairs retain probability zero. The diagnostic in
`replay.py` covers four public domains only. The quick check adds recorded
CallHome aggregates to verify the paper's five-domain pair results.
