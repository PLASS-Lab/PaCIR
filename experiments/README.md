# Reproducing the experiments

Use Python 3.12 and the pinned requirements from the repository root.

```sh
python -m pip install -r requirements.txt
python -B experiments/verify.py
```

The command checks the experiment file hashes, runs all verification modules and returns a nonzero exit status if a check fails. The original `code/verify.py` remains the entry point for the baseline evaluation. The modules below explain which values are recomputed from public inputs, which are reaggregated from recorded outputs, and where independent reruns are possible.

| Article / Supplement | Verification materials |
| --- | --- |
| Proposition 2, §5.3–5.4, §S6.4 | [Structural examples and conditional shortcut](structural/README.md) |
| §5.6.2, §S6.6 | [Exact non-risk search comparison](exact_search/README.md) |
| §5.7, §S7.6 | [Paired IRC results and file omissions](irc/README.md) |
| §5.5.1, §6.2, §S8 | [Controlled single-input errors](input_errors/README.md) |
| §5.7, §6.2, §§S7.7–S8 | [IRC sensitivity and the two omission mechanisms](continuation/README.md) |
| Table 4, §§5.4, 6.1, S9 | [Paired decisions, calibration, policy targets and review-order replay](probabilistic/README.md) |
| §§S9.1–S9.3 | [FS+PF model and split checks](probabilistic/fs/README.md) and [Bayesian model](probabilistic/bayes/README.md) |
| §6.2, §§S10.1–S10.3 | [Combined errors, graded omissions and source exclusion](coverage/README.md) |
| §S10.3 | [Independent call index and diagnostic scoring](coverage/independent/README.md) |

Each guide states which steps rerun the methods and which use recorded results. Default checks run offline. Original extraction pipelines, model calls, full five-domain parameter refitting and timing benchmarks are outside their scope.

Eligible real-world inputs are read from the existing public PaCIR data files under the terms in [DATA_LICENSES.md](../DATA_LICENSES.md). CallHome source transcripts, candidate sets, reference partitions, relation packets and per-window perturbation or selection details are excluded. Reported all-domain counts can still be checked using recorded aggregate contributions. Those contributions do not allow an independent rerun from CallHome inputs. Original runtime and memory summaries are based on measurements from the reported runs; a repeat run measures the new machine. The code and author-created results follow the licensing terms in the repository README.
