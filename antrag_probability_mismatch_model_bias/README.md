# Antrag-512 probability-model mismatch experiment

This directory contains the E0-E8 model-mismatch experiment for the frozen
Antrag-512 reference decoder.

## Frozen cohort and channel

- Source cohort: `antrag_512/data/real_keys.npz`
- Keys: indices 20 through 119 inclusive (100 keys; unchanged order).
- Full native object: four int8 polynomials and all 14 binary64 cache arrays.
- True channel for every group: (p_{01}^{true}=0.001),
  (p_{10}^{true}=0.05), independent bit flips.
- Model channel: E0-E8 values below; only these values enter the decoder.
- Each (group,key) receives a reproducible, group-specific seed:
  `[51214003, 0xB1A5, group_index, key_index]`.
  Thus each group has its own noise realization, as requested.

| Group | model p01 | model p10 |
|---|---:|---:|
| E0 | 0.10% | 5% |
| E1 | 0.08% | 5% |
| E2 | 0.12% | 5% |
| E3 | 0.10% | 4% |
| E4 | 0.10% | 6% |
| E5 | 0.08% | 4% |
| E6 | 0.08% | 6% |
| E7 | 0.12% | 4% |
| E8 | 0.12% | 6% |

## What is held fixed

The decoder implementation and its EC iterations, candidate rules, FFT
observation handling, LP/structured correction, reliability calculations,
public-key completion, native reconstruction and validation are imported
unchanged from `antrag_512/`. No key regeneration, oracle candidate selection,
failure-specific repair, or parameter tuning is performed.

The primary endpoint is exact equality of all 512 coefficients of both
original (f) and (g). The published public-completion branch is the primary
method. The all-cache structure branch is also recorded as a secondary result.
Four-polynomial exactness, where available, is diagnostic only and does not
replace the requested (f,g) endpoint.

The decoder function receives only noisy integer observations, noisy FFT/cache
observations, the public hint, and the model probabilities. True keys and
noise seeds are used outside the decoder for data generation and post-hoc
evaluation only.

## Reproduce locally

From the repository root on Linux x86-64 with a C compiler:

```bash
python -m pip install -r requirements.txt
python antrag_probability_mismatch_model_bias/run_experiment.py \
  --workers 2 --start-key 20 --keys 100 \
  --output antrag_probability_mismatch_model_bias/results
```

The output directory must not already exist. Results contain:

- `main_result_table.csv`: primary E0-E8 table (public-completion branch).
- `summary.csv/json`: primary and secondary branch summaries, with E0 deltas.
- `per_case.csv/json`: all 900 group-key runs, seeds and observation hashes.
- `recovery_rate.png/pdf`: exact (f,g) recovery plot.
- `experiment_metadata.json`: frozen protocol and decoder source hashes.

The GitHub Actions workflow
`.github/workflows/antrag-probability-mismatch.yml` runs the experiment and
commits the results under this directory. Its run and artifact are linked from
the repository Actions tab.
