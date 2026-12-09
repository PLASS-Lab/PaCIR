# Exact non-risk search (Section S6.6)

This comparison asks whether an admissible, non-risky partition exists at `K=1`. The iterative method inspects supported candidates and excludes failing configurations. The witness method encodes covering matchings for the same partition and issues one SAT call for the non-risk query. SAT means a non-risky partition exists. A standalone UNSAT does not by itself establish ALERT.

Run these commands from the PaCIR repository root:

```sh
python experiments/exact_search/verify.py
python -m pip install -r requirements.txt
python experiments/exact_search/replay.py --group smoke
python experiments/exact_search/replay.py --group all
```

**Recorded measurements.** `verify.py` uses only the Python standard library. It checks the printed wall-time, non-risk-time and peak-RSS medians, the completion counts and denominators in main Table 7 and supplementary Tables S11 and S12. It also checks the three inclusion-probability strata, inspection counts, jointly completed event counts, and selected-event coverage in Section S6.6.

| Cohort | Original comparison | What this release provides |
| --- | --- | --- |
| Main Table 7 | 60 synthetic final prefixes, 198 selected corpus prefixes, 5 earlier stops | Historical measurements for all 263 pairs. Fresh queries for 262 pairs. |
| Table S11 | 8 controls, 1 corpus diagnostic | Historical measurements and fresh queries for all 9 pairs. |
| Table S12 | 60 synthetic streams and 95 corpus windows | Historical whole-window measurements and outcome/coverage counts for all 155 pairs. The command above replays standalone queries. |

`recorded_marginals.json.gz` contains joint outcome counts and separate frequency distributions for each resource metric, cohort, and method. Each bin is `[integer units, count]`. Divide units by that metric's `unit_scales` to obtain seconds or MiB. Precision exceeds the printed precision. Standalone pairs were all completed. The stream wall-time and RSS medians use all attempted windows; cumulative non-risk times use windows completed by each method. Costs cannot be paired across metrics or traced from these distributions to individual windows. Verification recomputes medians from the stored counts rather than timing a new run.

**Fresh queries.** `replay.py` runs the public iterative engine and the witness extension in `engine_witness.py`. `--group smoke` executes one satisfiable and one unsatisfiable 48-cue control. Other choices are `controls` (8), `synthetic` (60), `prior` (5), `diagnostic` (1), `corpus` (197), and `all` (271). Each method runs in a fresh process, one worker at a time, with alternating order, no internal caps, and the published per-query external limits (120 s and 768 MiB, monitored every 50 ms). The worker confirms that its process ID matches the monitored PID. Windows reads the solver process peak working set directly; Linux reads its peak resident set from `/proc`. Both check the final worker-reported peak as well as sampling during execution. The historical measurements used Python 3.12.13, python-sat 1.9.dev15 and Glucose3. Fresh costs depend on the machine and runtime. Replay checks the two solver answers against the recorded logical outcome for every selected input.

The `standalone_panel.json.gz` file stores synthetic candidate sets and a list of query parameters with expected answers. The eight controls are rebuilt from the construction in S6.6. Public corpus windows are looked up by repository window ID in `data/inputs.json.gz`, using only candidate sets up to the specified prefix. Each released corpus mapping was checked against the full original candidate stream in original candidate order. The historical standalone cohort contains one restricted CallHome prefix; this accounts for the difference between 272 historical and 271 runnable pairs. It contributes only to pooled outcome counts and unlinked resource distributions. No CallHome input or case key is supplied.

The whole-window protocol in S6.6 used 120 s/768 MiB per stream and restored limits of 500,000 variables, 2,000,000 clauses, 100,000 conflicts per SAT call, and 1,000 inspections per event. An interrupted window can leave later events unattempted. Standalone results do not predict whole-window completion.

