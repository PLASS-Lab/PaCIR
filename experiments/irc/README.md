# IRC linkage comparison (Section 5.7 and Supplementary Section S7.6)

Run `python -B experiments/irc/verify.py` from the PaCIR repository root. Add `--output irc-results.json` to save every reconstructed cell. No language-model service, source messages, or additional data download is needed.

The script reads the repository's archived `data/irc.json.gz`. It recomputes risk for each feasible reference and predicted partition using the public matching code and compares each prediction-based verdict to the archived verdict. It then pairs the archived PaCIR output and reference risk by window, cue prefix, and threshold. PaCIR verdicts and the original model's predictions are **archived**; the solver, model inference, and original runtime measurements are not rerun here.

`reported.json` transcribes the manuscript's comparison values. File aliases `f01` through `f10` follow the printed order in Table S18. S17 rows give the reference-risky and reference-non-risky counts, false SAFE count and percentage, false ALERT count and percentage, and PaCIR decisions and percentage. S18 and S19 rows show the full prefix count, count with feasible predictions, and three lists (PaCIR decisions on all prefixes, PaCIR decisions on feasible predictions, DLA errors), each ordered by K = 1, 3, 5. S19 recomputes the nine-file totals after each omission. The verifier also checks unpredicted and infeasible prefixes, paired deferrals, and the range of omission-specific error rates.

At K = 1 the complete cohort contains 903 prefixes, of which 484 have feasible predictions and 58 have an incorrect DLA verdict. Omitting f04 leaves 5 errors among 365 feasible predictions. There are ten overlapping omission cohorts and prefixes overlap within each window.
