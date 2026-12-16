# Probabilistic linkage and review replay

Run `python -B experiments/probabilistic/verify.py` from the repository root with Python 3.12. This reconstructs the event-level comparisons in Table 4 and Sections 5.4, 6.1 and S9 using stored estimates. It is a separate step from rerunning model inference.

- [FS+PF](fs/README.md) includes the fitted pair scoring model, exact and particle calculations, calibration and decision procedures, and a separate pair-level diagnostic.
- [Bayesian model](bayes/README.md) includes exact assignment counting, the sequential sampler and a calibration replay. Compiling the sampler is only required for fresh particle runs.
- Both guides distinguish replay with the original fitted parameters from refitting on the four redistributable domains. The latter changes the development data.

## What the check does

For each K in 1, 3 and 5, the script joins the public scores to the original risk labels by exported window and one-based cue position. It checks the two seeded logistic transformations and decisions, computes squared error and ten-bin expected calibration error, and applies all four pairs of development error targets. The targets constrain development decisions, not evaluation error rates. Counters for the restricted domain are added before calculating rates or taking absolute calibration gaps.

At K = 1 the paired analysis uses the original withheld-relation PaCIR verdict for the same event. Among PaCIR deferrals, the fields printed for each method give correct additional decisions, incorrect decisions, SAFE decisions and false SAFE decisions. The single UNKNOWN is outside the deferred subset.

The priority replay joins the final cue to the partial-immediate relation condition. It ranks deferred windows within each scope, using SHA-256 of `budget-r1-0|` followed by the exported ID to break ties. Each output row lists the queue length, selected windows, relation count, SAFE and ALERT after accepting the specified relations. The relation-budget check uses whole windows and stops at the first overrun. This is a retrospective replay of reference information. It does not measure staff effort or authorize disclosure.

## Files and scope

| File | Contents |
|---|---|
| `scores.csv.gz`, `scores-k3.csv.gz`, `scores-k5.csv.gz` | 45,294 events per file, 2,234 public windows. Columns give ID, position, risk label, fold, then raw risk, calibrated risk and verdict for each model and seed. The primary seed is 1729 and the second is 2718. |
| `evaluation.json` | Logistic coefficients and lower/upper cutoffs by model, evaluation fold, K and development target. |
| `callhome_aggregates.json` | For 260 restricted events, additive counts, squared-error sums and signed residual sums by probability bin. Queue checks use only aggregate restricted counts, costs and decisions among the originally selected records per scope and order. |
| `targets.json` | Numerical checks from the article and supplement. Model/K rows give raw and calibrated Brier, raw and calibrated ECE, and seed changes. Domain rows give risky, non-risky, then decisions, false SAFE and false ALERT by model. Target rows give decision, false-safe and false-alert rates in percent. |

The full five-domain queue membership, tie placement and restricted scores cannot be independently reconstructed. For each queue the verifier accounts for the restricted contributions, then takes the corresponding prefix of the public ranking. Reported timings and hardware-dependent pilot measurements are separate from these checks. No source transcripts or restricted per-window inputs are required. See the [data terms](../../DATA_LICENSES.md).
