# Structural checks and conditional omission of non-risk search

From the repository root, with the Python 3.12 dependencies in `requirements.txt` installed, run:

```sh
python -B experiments/structural/verify.py
```

The command reads the existing `code/` and `data/` release, prints two JSON summaries, and exits with an error on a failed check. It runs both solver versions on real public prefixes; allow several minutes on a laptop. Keep Python assertions enabled. The solver uses the existing Glucose 3 backend and the base engine's default limits and reductions.

| Article result | How it is checked |
| --- | --- |
| Table 2, §5.3, Supplementary Table S2 and §S6.4 | Generate the 12 block-bound and 45 separation inputs at K = 1, 3, 5. Predict each verdict from the construction. Independently enumerate allowable partitions and count injective assignments with a memoised suffix count; keep only candidates that extend to a complete assignment. Compare the resulting verdict with both PaCIR implementations. |
| Table 2, K = 1 | For the two open examples check the merged/separate assignment counts (24 + 72 and 48 + 48), raw-to-supported counts in both partitions, and DEFER/SAFE verdicts. Repeat on the two *additional* eight-identifier controls. The two additional inputs are outside the 57. |
| §5.4 and §S6.3–S6.4, change after refinement | Select Hall-positive events without direct risk from the public K = 1, no-relations records. There are 37 among 45,553 completed events. Reconstruct a three-block witness for each from public candidate sets, enumerate its two assignments, and compare with the merged partition and the reference-risk record. All 37 are in five public ATT&CK/Ubuntu IRC windows. The one-based witness block positions in `verify.py` are post-hoc certificates. |
| §5.6 and §S6.4, shortcut | On all 135 prefixes of these five windows, run the original and the alternate engine with fresh solvers, then check the verdict, possible/certain indicators, interruption reason, and shortcut use. The 37 qualifying prefixes require 343 non-risk inspections in the original and zero in the alternate. The remaining 98 receive the ordinary decision procedure. |
| §S6.4, latency | Recalculate the original round totals and their medians from `shortcut_measurements.csv`. The table below reports recorded wall time. The live rerun checks logical outputs and inspections. Latency depends on hardware and software. |

The 57 unique controlled inputs span 19 pilot and 38 subsequent cases. The verified verdict counts are 33 SAFE, 12 DEFER, 9 ALERT, and 3 INCONSISTENT. At K = 1, the 37 corpus changes occur in three ATT&CK windows (8, 1, 2) and two IRC windows (22, 4). Counts refer to correlated prefixes, not individuals.

| Original timing cohort | Paired rounds | Baseline median (s) | Shortcut median (s) |
| --- | ---: | ---: | ---: |
| Qualifying 37 | 6 | 3.778 | 2.415 |
| All 135 | 2 | 12.696 | 11.366 |
| Remaining 98 | 2 | 8.911 | 8.940 |

The CSV retains window alias, prefix length, round, arm, verdict, shortcut indicator, non-risk inspection count, and wall time in nanoseconds from 836 recorded executions. Rows preserve the original within-pair order. A is the original engine; B is `engine_shortcut.py`. Each arm timed solver construction through disposal on a prepared input. The percentage reduction is calculated from the unrounded medians. This cohort was selected for the presence of a refinement-only risk; the timings describe these windows.

The live data inputs are the repository's `data/inputs.json.gz` and `data/methods-k1.jsonl.gz`. Full-cohort denominators are read from the public baseline records, including already-released CallHome outcomes. Every corpus witness and live shortcut rerun uses publicly distributed ATT&CK or Ubuntu IRC inputs. The added CSV contains only those five windows.
