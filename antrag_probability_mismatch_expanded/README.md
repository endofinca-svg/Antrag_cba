# Antrag-512 expanded probability-model mismatch experiment

This separate follow-up uses the same frozen 100-key cohort (indices 20..119)
and unchanged reference decoder, with a broader 3x3 model-probability grid.

True channel in every group: p01_true=0.001 (0.10%), p10_true=0.05 (5%).

Model grid:
- p01_model in {0.0005, 0.0010, 0.0015} (0.05%, 0.10%, 0.15%)
- p10_model in {0.03, 0.05, 0.07} (3%, 5%, 7%)

X0-X8 cover all combinations. X4 is an internal matched-model control using a
fresh disjoint seed namespace and fresh noise samples, not copied from the
previous experiment.

Exactly one workflow run is intended. Runner, workflow and README are added
in one atomic Git commit. The workflow triggers only when run_expanded.py is
pushed; its result commit does not trigger another run. Concurrency is
serialized, and result pushes rebase before pushing.

## Reproduce

From repository root on Linux x86-64:

```bash
python -m pip install -r requirements.txt
python antrag_probability_mismatch_expanded/run_expanded.py --workers 2 \
  --start-key 20 --keys 100 \
  --output antrag_probability_mismatch_expanded/results
```

Results include main_result_table.csv, summary.csv/json, per_case.csv/json,
random seeds, observation hashes, recovered f,g coefficients, recovery-rate
figures and decoder source hashes. Primary success requires exact equality of
all coefficients of both f and g.
