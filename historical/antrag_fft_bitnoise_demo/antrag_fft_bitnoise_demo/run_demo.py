"""Reproduce a finite eight-dimensional bit-noise experiment, not a 512-key attack."""
import ctypes as ct
import hashlib
import json
import math
from pathlib import Path
import subprocess
import time

import numpy as np

ROOT = Path(__file__).resolve().parent
U64 = ct.POINTER(ct.c_uint64)
I8 = ct.POINTER(ct.c_int8)
F64 = ct.POINTER(ct.c_double)


def load_engine():
    subprocess.run([
        "cc", "-std=c11", "-O3", "-march=native", "-shared", "-fPIC",
        "-I", str(ROOT / "source"), str(ROOT / "engine.c"),
        str(ROOT / "source/fft.c"), str(ROOT / "source/fpr.c"),
        "-lm", "-o", str(ROOT / "libtoy.so")
    ], check=True)
    lib = ct.CDLL(str(ROOT / "libtoy.so"))
    lib.toy_init_pool.restype = ct.c_int64
    lib.toy_encode.argtypes = [I8, U64]
    lib.toy_encode.restype = None
    lib.toy_get_candidate.argtypes = [ct.c_size_t, I8, F64]
    lib.toy_infer.argtypes = [U64, ct.c_double, ct.c_double, ct.c_int, F64, F64, F64]
    lib.toy_infer.restype = ct.c_int64
    lib.falcon_inner_iFFT.argtypes = [F64, ct.c_uint]
    lib.falcon_inner_iFFT.restype = None
    return lib


def encode(lib, values):
    a = np.asarray(values, dtype=np.int8)
    out = np.zeros(9, dtype=np.uint64)
    lib.toy_encode(a.ctypes.data_as(I8), out.ctypes.data_as(U64))
    return out


def unpack_words(words):
    return np.unpackbits(words.view(np.uint8), bitorder="little")


def infer(lib, observed, p01, p10, mode=0, posterior=False):
    gap = ct.c_double()
    best_p = ct.c_double()
    correct = np.zeros(16)
    index = lib.toy_infer(observed.ctypes.data_as(U64), p01, p10, mode,
                         ct.byref(gap), correct.ctypes.data_as(F64) if posterior else None,
                         ct.byref(best_p) if posterior else None)
    assert index >= 0
    a = np.zeros(8, dtype=np.int8)
    fft = np.zeros(8)
    assert lib.toy_get_candidate(index, a.ctypes.data_as(I8), fft.ctypes.data_as(F64)) == 0
    return a, fft, gap.value, correct, best_p.value


def transition_counts(original, observed):
    x, y = unpack_words(original), unpack_words(observed)
    return {str(a) + str(b): int(np.sum((x == a) & (y == b)))
            for a in (0, 1) for b in (0, 1)}


def report_sample(lib, truth, original, observed, p01, p10, sample, count):
    a, fft, gap, correct, posterior = infer(lib, observed, p01, p10, posterior=True)
    changed = unpack_words(original ^ observed)
    source_fft = original[1:].view(np.float64)
    noisy_fft = observed[1:].view(np.float64)
    inverse = noisy_fft.copy()
    with np.errstate(all="ignore"):
        lib.falcon_inner_iFFT(inverse.ctypes.data_as(F64), 3)
    integer_only = infer(lib, observed, p01, p10, mode=1)
    fft_only = infer(lib, observed, p01, p10, mode=2)
    rivals = [truth.tolist(), [0, 2, 1, 1, 1, 0, 0, 0], [1, 2, 1, 1, 1, 0, 0, 1]]
    comparisons = []
    for rival in rivals:
        counts = transition_counts(encode(lib, rival), observed)
        lp = (counts["00"] * math.log1p(-p01) + counts["01"] * math.log(p01)
              + counts["10"] * math.log(p10) + counts["11"] * math.log1p(-p10))
        comparisons.append({"candidate": rival, "counts": counts, "log_likelihood": lp})
    return {
        "trial_index": sample, "p01": p01, "p10": p10, "truth": truth.tolist(),
        "observed_integer": observed[:1].view(np.int8).tolist(),
        "source_fft": source_fft.tolist(), "observed_fft": [repr(x) for x in noisy_fft.tolist()],
        "source_hex": [f"{int(v):016x}" for v in original],
        "observed_hex": [f"{int(v):016x}" for v in observed],
        "integer_flipped_bits": [np.flatnonzero(v).tolist() for v in changed[:64].reshape(8, 8)],
        "fft_flipped_bits": [np.flatnonzero(v).tolist() for v in changed[64:].reshape(8, 64)],
        "inverse_noisy_fft": [repr(v) for v in inverse.tolist()],
        "map": a.tolist(), "log_gap": gap,
        "posterior_error_upper_bound": min(1., (count - 1) * math.exp(-gap)),
        "word_correct_posterior": correct.tolist(),
        "posterior_rounded_double": posterior,
        "integer_only_map": integer_only[0].tolist(), "integer_only_gap": integer_only[2],
        "fft_only_map": fft_only[0].tolist(), "fft_only_gap": fft_only[2],
        "candidate_likelihoods": comparisons,
    }


def main():
    started = time.monotonic()
    lib = load_engine()
    count = lib.toy_init_pool()
    assert count == 2882400
    settings = [("asymmetric", .001, p) for p in (.01, .05, .1)]
    settings += [("symmetric", p, p) for p in (.001, .01, .05, .1)]
    truths = {"f": [1, 3, 1, 1, 1, 0, 0, 0], "g": [-1, 2, -2, 1, 0, 1, 0, 0]}
    rows, examples = [], []
    for label, raw_truth in truths.items():
        truth = np.array(raw_truth, dtype=np.int8)
        original = encode(lib, truth)
        bits = unpack_words(original)
        ones_i = bits[:64].reshape(8, 8).sum(axis=1)
        ones_b = bits[64:].reshape(8, 64).sum(axis=1)
        seed = 20261207 if label == "f" else 20261208
        draws = np.random.default_rng(seed).random((100, 576))
        for kind, p01, p10 in settings:
            flips = draws < np.where(bits == 0, p01, p10)
            observations = np.packbits(bits ^ flips, axis=1, bitorder="little").copy().view(np.uint64)
            intact_i = np.all(~flips[:, :64].reshape(100, 8, 8), axis=2)
            intact_b = np.all(~flips[:, 64:].reshape(100, 8, 64), axis=2)
            prefixes = np.all(~flips[:, 64:].reshape(100, 8, 64)[:, :, 44:], axis=2)
            raw_ok = int(np.sum(np.all(intact_i, axis=1)))
            inverse_ok = map_ok = inferred_words_ok = 0
            constant_sum_detection = {"true_positive": 0, "false_positive": 0, "false_negative": 0}
            min_gap = float("inf")
            for trial, observed in enumerate(observations):
                candidate, fft, gap, _, _ = infer(lib, observed, p01, p10)
                map_ok += int(np.array_equal(candidate, truth))
                predicted_i = candidate == observed[:1].view(np.int8)
                predicted_b = fft.view(np.uint64) == observed[1:]
                inferred_words_ok += int(np.sum(predicted_i == intact_i[trial]) + np.sum(predicted_b == intact_b[trial]))
                min_gap = min(min_gap, gap)
                inverse = observed[1:].view(np.float64).copy()
                # This only detects inconsistency among the four real components.
                # A small residual cannot certify that those four words are intact.
                real_sum = np.sum(inverse[:4])
                detected = not np.isfinite(real_sum) or abs(real_sum - 4*np.rint(real_sum/4)) > 1e-10
                corrupted = not np.all(intact_b[trial, :4])
                constant_sum_detection["true_positive"] += int(detected and corrupted)
                constant_sum_detection["false_positive"] += int(detected and not corrupted)
                constant_sum_detection["false_negative"] += int(not detected and corrupted)
                with np.errstate(all="ignore"):
                    lib.falcon_inner_iFFT(inverse.ctypes.data_as(F64), 3)
                    inverse_ok += int(np.array_equal(np.rint(inverse), truth))
            p_i = (1-p01)**(8-ones_i) * (1-p10)**ones_i
            p_b = (1-p01)**(64-ones_b) * (1-p10)**ones_b
            row = {
                "label": label, "seed": seed, "kind": kind, "p01": p01, "p10": p10,
                "runs": 100, "raw_integer_vector_intact": raw_ok,
                "intact_integer_words": int(intact_i.sum()), "intact_float_words": int(intact_b.sum()),
                "intact_float_prefix20": int(prefixes.sum()),
                "runs_without_any_intact_double": int(np.sum(~intact_b.any(axis=1))),
                "inverse_fft_round_success": inverse_ok, "joint_map_success": map_ok,
                "map_word_status_correct_out_of_1600": inferred_words_ok, "minimum_log_gap": min_gap,
                "constant_sum_detection": constant_sum_detection,
                "expected_integer_intact_fraction": float(p_i.mean()),
                "expected_float_intact_fraction": float(p_b.mean()),
                "source_integer_ones": ones_i.tolist(), "source_float_ones": ones_b.tolist(),
            }
            rows.append(row)
            if label == "f" and kind == "asymmetric":
                examples.append(report_sample(lib, truth, original, observations[1], p01, p10, 1, count))
            print(json.dumps(row), flush=True)
            result = {
                "candidate_count": count, "candidate_prior": "uniform on [-3,3]^8 with odd sum",
                "assumptions": "Independent bits. Fixed illustrative polynomials, not valid Antrag-512 keys. Same compiled FFT for generation and inference. Truth only used for scoring.",
                "rows": rows, "examples": examples,
                "source_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT / "source").iterdir()},
                "seconds": time.monotonic() - started,
            }
            (ROOT / "results.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    lib.toy_free_pool()


if __name__ == "__main__":
    main()
