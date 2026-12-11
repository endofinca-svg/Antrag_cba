# Mitaka implementation and sampler audit — 2026-12-02

## Scope and source identity

- Primary paper: Espitau et al., *MITAKA: A Simpler, Parallelizable, Maskable Variant of FALCON*, EUROCRYPT 2022; author-hosted full version (52 PDF pages), https://espitau.github.io/bin/mitaka.pdf . Locally: `mitaka_sources/mitaka.pdf`, text `mitaka_sources/mitaka.txt`.
- Author implementation: https://github.com/espitau/Mitaka-EC22 . Pinned commit **7429ff97fe8054fc2289acbe497104f82c1790ab**, committed 2022-02-20. Verified GitHub commits/main. The primary paper §6 (PDF pp.17–18) explicitly identifies this repository as its C implementation.
- Source files obtained with the GitHub connector, saved locally with CRLF converted to LF under `mitaka_sources/mitaka_c` and `mitaka_sources/utility_scripts`.
- Exact provenance and SHA256 of locally normalized source: `mitaka_sources/manifest.json`. Reproducible C source and Python driver: `mitaka_sources/source_probe.c`, `mitaka_sources/run_probe.py`; outputs `mitaka_sources/source_probe_results.json`. Command: `python mitaka_sources/run_probe.py`.
- The C program is a **benchmark/prototype with hard-coded, publicly known test keys**. This is valid for representation auditing and deterministic identity checks. It is not a fresh-key dataset and cannot by itself establish security-relevant recovery success rates. Key generation is in separate Sage files.

## Verified storage facts

`mitaka_c/poly.h:7–27` declares a `poly` as `fpr coeffs[MITAKA_D]`, and `secret_key` has the following 14 poly fields:

| Fields | Meaning after `precomp` | 512 bytes | 1024 bytes |
|---|---|---:|---:|
| b10,b11,b20,b21 | FFT basis B, four polynomials | 16384 | 32768 |
| GSO_b10,GSO_b11,GSO_b20,GSO_b21 | FFT **unnormalized** ring GSO basis | 16384 | 32768 |
| beta10,beta11,beta20,beta21 | conjugated normalized GSO rows | 16384 | 32768 |
| sigma1,sigma2 | FFT perturbation multipliers | 8192 | 16384 |
| Entire `secret_key` | 14 arrays of n doubles | **57344** | **114688** |

`mitaka_c/fpr.h:40–47` wraps a native double: `typedef struct { double v; } fpr;`. The C probe confirms sizeof(fpr)=8 and alignment of sk=8 in this environment. No int8 f,g,F,G members occur in this struct. Those ANT-RAG storage facts and its 59392-byte object must not be copied into a Mitaka model.

`precomp.c:152–157` loads four coefficient arrays then FFT-transforms them **in place**, before computing GSO/sigma/beta. Runtime basis arrays are therefore not integer coefficient arrays. The publicly known benchmark source arrays remain globals, which is benchmark-specific and cannot count as independent secret leakage in a meaningful experiment.

The comments on GSO fields in `poly.h:17–20` incorrectly suggest division by the squared norm. Actual code `precomp.c:50–80` computes unnormalized GSO. `precomp.c:123–148` performs the normalization and conjugation into the beta arrays. Use executable definitions, not these header comments.

The active `sampler` (`sign.c:53–106`) reads **10 arrays**: four B arrays, four beta arrays, two sigma arrays. It does not read the four GSO fields after precomputation. Those 10 arrays total 40960 B / 81920 B at n=512/1024. Entire object is larger because the GSO remains resident. Further memory accounting needs a selected snapshot moment: stack temporaries and benchmark globals are separate.

The primary paper's Table 4 (PDF p.18) labels expanded private key sizes 16 / 32 kB; these are **not the `sizeof(secret_key)` of the pinned public C struct**. Do not silently treat either as a measured substitute for the other; report version and exact definition. This audit does not explain the discrepancy.

FFT layout (`fft.c:169–194`) stores n/2 complex values in n doubles: real parts first, imaginary parts second, with bit-reversed indexing. No two conjugate spectra are physically present just because conjugate symmetry exists algebraically.

## Exact algebra and stored relationships

Use paper convention, basis columns b1=(f,g), b2=(F,G), fG-gF=q. Public h=g/f mod q, lattice {(u,v): uh-v=0 mod q}. At each complex embedding define S=|fhat|²+|ghat|². Then

- GSO b1 = b1 (code copies it bit for bit);
- GSO b2 = (-q conjugate(ghat)/S, q conjugate(fhat)/S);
- beta1=(conjugate(fhat)/S, conjugate(ghat)/S);
- **beta2=(-ghat/q, fhat/q)**;
- sigma1²=σ²/S-r²;
- sigma2²=σ² S/q²-r²;
- (sigma1²+r²)(sigma2²+r²)=σ⁴/q².

These follow by two-dimensional Gram-Schmidt and det B=q, and are ideal-real identities. Actual floating-point computations satisfy them up to rounding. Exact repeated b1/GSO_b1 bytes are a distinct stronger implementation property. IEEE words of computed beta2 must not be equated bitwise with the mathematical scaled values without accounting for the actual computation graph.

This is a promising scheme/implementation-specific research route: compare base FFT observations, true duplicate observations, linearly scaled beta2 observations, nonlinear normalized beta1 observations, and paired variance observations. Treat all as deterministic functions of the same secret, with likelihood factorization justified only by conditional independence of corruption across physical locations. Avoid claiming algebraically dependent fields give independent secret information without modeling their physical observations.

## Source probe results

Both supplied public benchmark keys were checked using integer negacyclic multiplication and q=12289:

| Check | n=512 | n=1024 |
|---|---:|---:|
| det coefficient zero | 12289 | 12289 |
| other det coefficients nonzero | 0 | 0 |
| hf-g=0 mod q | true | true |
| hF-G=0 mod q | true | true |
| b1/GSO_b1 bytes identical | true | true |
| max abs beta20+ghat/q | 8.33e-17 | 2.53e-16 |
| max abs beta21-fhat/q | 9.74e-17 | 2.90e-16 |
| max abs GSO20 formula error | 3.59e-13 | 6.57e-13 |
| max abs GSO21 formula error | 6.11e-13 | 1.29e-12 |
| max abs sigma1 squared identity error | 1.07e-14 | 1.42e-14 |
| max abs sigma2 squared identity error | 2.70e-13 | 8.17e-13 |

These are deterministic checks on two public examples, not confidence intervals or recovery results. Floating tolerance generalization needs multiple fresh keys and build settings.

## Key-generation geometry and the ANT-RAG distinction

Paper Lemma 1 (PDF p.7):

|B|_K² = max(max_j S_j, max_j q²/S_j).

With α=|B|_K/sqrt(q), a quality cutoff α≤α0 is equivalent to

q/α0² ≤ S_j ≤ q α0² for every j.

Thus **Mitaka already has a spectral annulus condition on the combined squared magnitude of (f,g)**. It is wrong to claim only ANT-RAG has any band geometry. What differs is how keys are generated and the resulting distribution: Mitaka samples Gaussian coefficients, forms pairwise sums, tests recycled pairings and Galois conjugates, and retains quality-acceptable pairs; ANT-RAG directly samples in the embedding annulus before rounding/acceptance. A chosen Mitaka empirical prior must reflect conditioning and candidate selection; independent unconditioned Gaussian coefficient priors are only approximations/baselines.

`keygen_serial.sage:7–12` has α0=2.04 (512), 2.33 (1024); lines 44–50 implement quality; lines 52–150 list generation, pairwise sums and Galois permutations; lines 174–201 accept only quality≤thr and then compute F,G. Keygen defaults use sigma0=1.17 sqrt(q/(4n)), summing two sampled Gaussians. This does not imply an exact iid Gaussian output distribution after acceptance and best-candidate selection.

**Important version discrepancy:** the C fixed 512 benchmark key has measured α=2.0489777900760515, above the Sage default 2.04. Its S_min=2932.756353499197, S_max=51593.03139614029. For 1024 α=2.327037979196859 (<2.33), S_min=2269.3924278332292, S_max=65143.8545426442. Do not use α0=2.04 as a hard truth-preserving filter for the precomputed 512 example. Generate fresh threshold-controlled keys or clearly separate this benchmark from that population. Both keys meet nonnegative perturbation covariance for the C sigma settings.

## Sampling characteristics

Paper §3.2, Algorithm 3 (PDF p.9), Appendix H Algorithm 13: replace Falcon's recursive FFO integer descent by two ring-level nearest-plane stages. In each stage, add key-dependent continuous Gaussian perturbation with sigma_i, then perform coefficientwise discrete Gaussian rounding with small fixed width r. First sample x2, update c1=c-x2 b2, then sample x1; output x1 b1+x2 b2. It remains a dependent two-stage process, even though within ring phases significant parallelism is available.

`param.h`: q=12289, default n=1024, r=1.32, r²=1.7424; σ²=89985.416 for512 and116245 for1024. `samplerZ.c:8–55` uses a 13-entry uint64 CDT, a random sign and rejection using exp((z0²-(z-u)²)/(2r²)). CDT is a public constant table, not secret-key redundancy. `normaldist.c` uses Box–Muller and rescales directly to generate FFT-distributed normal inputs (do not rely on its loose standard-deviation comment for the numerical normalization).

The sampler design changes **which secret-derived precomputations reside in memory**, thereby changing the cold-boot observation code. A passive cold-boot snapshot is not a timing/power trace, and sampler random variables are not automatically available. Snapshot of offline y_i/randomness is a separate stronger observation scenario, requiring explicit time/lifetime and captured-region definitions.

MitakaZ and masked implementations are distinct representations with integer Gram-root/fixed-point/NTT arithmetic; they cannot be assumed to use these binary64 buffers. Scope first paper to this unmasked floating-point hybrid implementation; introduce another implementation only as a separate audited experiment.

## Research design implications

1. Primary scenario should be a noisy **expanded binary64 sk object**, not noisy int8 f,g. An integer-only scenario is an implementation variant and needs a real serializer/snapshot that stores it.
2. Synthetic inputs should first be fresh Mitaka quality-controlled keys; pass them through the exact reference expansion code in a pinned build; then corrupt bytes. Seeded FFTs of arbitrary Gaussian pairs are construction tests, not Mitaka key samples.
3. Compare baseline FFT denoising → duplication only → beta2 linear redundancy → beta1/GSO/sigma constraints → public-key completion. The last step's improvement must not be attributed entirely to Mitaka.
4. Exact equality checks: integer public key and NTRU equations only after candidate reconstruction. Floating consistency: ULP/interval model or calibrated residual, not literal equality and not one ad hoc tolerance for all fields.
5. Need to distinguish original-byte exact recovery, original integer basis recovery, f,g recovery, and recovery of some valid equivalent signing basis.
6. Remove GSO arrays after expansion as a concrete defense candidate: static signature code never reads them. This reduces 14→10 resident arrays; speed/memory and attack impact must be measured. It does not remove beta2 copies mathematically or guarantee cold-boot protection.

## URLs for parent citation/reopening

- Paper: https://espitau.github.io/bin/mitaka.pdf (web ref available in agent: turn686517359view0; parent must reopen to cite).
- Struct: https://github.com/espitau/Mitaka-EC22/blob/7429ff97fe8054fc2289acbe497104f82c1790ab/mitaka_c/poly.h#L7-L27
- Scalar type: https://github.com/espitau/Mitaka-EC22/blob/7429ff97fe8054fc2289acbe497104f82c1790ab/mitaka_c/fpr.h#L40-L47
- Expansion: https://github.com/espitau/Mitaka-EC22/blob/7429ff97fe8054fc2289acbe497104f82c1790ab/mitaka_c/precomp.c#L40-L159
- Sampler: https://github.com/espitau/Mitaka-EC22/blob/7429ff97fe8054fc2289acbe497104f82c1790ab/mitaka_c/sign.c#L53-L106
- Keygen: https://github.com/espitau/Mitaka-EC22/blob/7429ff97fe8054fc2289acbe497104f82c1790ab/utility_scripts/keygen_serial.sage
