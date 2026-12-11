# Mitaka-512: 100 fresh Sage keys, three cold-boot bit channels

This experiment uses the authors' actual Sage sampler, pair-selection algorithm,
and exact `computeFG` function. It does not reuse their public precomputed key or
the earlier NumPy key-generation port.

Upstream: `espitau/Mitaka-EC22`, commit
`7429ff97fe8054fc2289acbe497104f82c1790ab`. See `vendor/mitaka/UPSTREAM.json`.

The source uses `n=512, q=12289, sigratio=1.17, m=16, ng=256, thr=2.04`.
We preserve `early=False` and `alg='qf'`. One compatibility change replaces the
Python identity test `alg is 'qf'` with the intended equality test. The rest of the
Sage source is preparsed and executed directly.

The raw Sage prototype may return rational rather than integral F/G. Its wrapper
rejects nonintegral bases and f that is not invertible mod q, as required for the
C convention h=g/f. It imposes no additional requirement that g be invertible,
that both f/g have odd coefficient sum, or that the old Falcon solver succeed.
All such rejections and per-key independent 256-bit seeds are recorded.

## Frozen experimental protocol

- 100 distinct valid keys, one corrupted observation per key at each rate.
- p01 = P(observed 1 | original 0) = 0.001.
- p10 = P(observed 0 | original 1) is 0.01, 0.05, or 0.10.
- Across rates the same uniform draws are reused for a key; keys and physical
  storage regions use independent noise seeds. Rates are paired comparisons.
- Corruption is applied to original raw storage bits, including all sign,
  exponent, and mantissa bits of double values, with the same channel rates.
- Main recovery consumes double-encoded integer f/g, their primary FFT buffers,
  and intact h. GSO copies, F/G observations, beta and sigma observations are not
  consumed by the inference likelihood. No extra ablation rates are run.
- Original EC moment routines, scalar precision, 0.5 damping, six high mantissa
  bits in quadrature, prior, maximum 20 rounds, candidate generation and public
  completion gate are unchanged; hashes are in `frozen_inference.json`.
- The final NTRU completion uses the authors' Sage computeFG on recovered f/g.
  The earlier Falcon completion is measured only as an input audit, because it
  does not support all valid parity patterns of Mitaka keys. Completion does not
  read original F/G. There is no completion cache across noisy trials.
- The C expansion adapter accepts exact double integer values for all four
  polynomials, avoiding an unsupported int8 restriction on Mitaka's stored F/G.
- Decoder and completion processes deny file reads from reference-key folders.
  Recovery files are written before a separate evaluator compares to truth.
- There is no physical acquisition stage; all keys are self-generated test data.

## C representation

Each `c_keys/key_NNN.c` contains the actual declarations
`double precomp_b10[512]`, `precomp_b11`, `precomp_b20`, `precomp_b21`, and
`precomp_h`, with the new key's coefficients. Each file is compiled independently
and read back as C arrays. Those exact values are loaded into the original C
precomputation functions. The runtime library embeds zero tables instead of the
authors' fixed public test key; the original mathematical functions are intact.

Every generated key is checked for the exact NTRU relation, public-key relation,
four FFT blocks, first-row GSO byte copies, finite expanded cache, and signature
verification. These checks do not filter by recovery success.

## Files

- `generation/`: 100 independent seeds, exact Sage outputs, validity rejections.
- `c_keys/`: 100 compiled-and-checked C precomputed-array source files.
- `evaluation_only/`: clean original storage, for post-output evaluation only.
- `inputs/`: 300 corrupted snapshots plus public keys, without truth or noise seeds.
- `noise_metadata/`: separate noise seeds and realized 0-to-1/1-to-0 counts.
- `results/`: per-case status, rounds, trace, candidates and recovered outputs.
- `evaluation.json`, `per_case_results.csv`, `summary.csv`: exact reference scoring.
- `input_audit.json`: all 100 conversion and algebra checks, old-solver diagnostic.
- `sage_packages.json`, `system_versions.json`: actual environment versions.

## Reproduction

Linux with a C compiler is required. Ordinary Python needs NumPy, SciPy and
threadpoolctl. Sage key generation and completion use the separately installed
conda environment. The actual run used Sage 10.10 and its packaged NumPy; recovery
uses the ordinary Python numerical environment recorded in system_versions.json.

Install micromamba at `runtime/bin/micromamba`, then create the Sage environment:

```bash
runtime/bin/micromamba create -y -r "$PWD/runtime/mamba_root" \
  -p "$PWD/runtime/sage" -c conda-forge --strict-channel-priority \
  'sagelib=10.10' 'python=3.12' 'numpy=2.5.5'
```

For existing saved keys, generation can be skipped. To regenerate with the saved
seeds, first move the existing key JSON files to a separate directory, preserving
all `seed_NNN.txt` files. Do not mix alternative experiments into `results/`.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 runtime/bin/micromamba run \
  -p "$PWD/runtime/sage" python keygen_batch.py --count 100 --workers 4
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 prepare_new_inputs.py --count 100
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 run_recovery.py --first 100 --workers 4
python3 evaluate_batch.py --expected 300
```

Completed recovery cases are skipped. Regenerating inputs checks that any
existing observed arrays remain identical. To rerun timings, move the complete
results directory first and retain it for comparison. Environment binaries and
build products are omitted from the reproducibility archive; all required
research sources, keys, observations, outputs and logs are included.
