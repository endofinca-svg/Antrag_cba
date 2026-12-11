"""512-dimensional rounded-Gaussian storage experiment. No oracle decoding."""
import argparse
import ctypes as ct
import json
import math
from pathlib import Path
import shutil
import subprocess
import time

import numpy as np
from scipy.special import log_ndtr, logsumexp
from threadpoolctl import threadpool_limits
from float_posterior import float_posterior

ROOT = Path(__file__).resolve().parent
N = 512
SIGMA = 3.5
VALUES = np.arange(-128, 128)
U8_BITS = np.unpackbits(VALUES.astype(np.int8).view(np.uint8)[:, None], axis=1, bitorder="little")
LOWER_LOGCDF = log_ndtr(-(np.abs(VALUES) - .5) / SIGMA)
UPPER_LOGCDF = log_ndtr(-(np.abs(VALUES) + .5) / SIGMA)
LOG_PRIOR = LOWER_LOGCDF + np.log(-np.expm1(UPPER_LOGCDF - LOWER_LOGCDF))
VAR_INT_PRIOR = float(np.sum(np.exp(LOG_PRIOR) * VALUES**2))


class Transform:
    def __init__(self):
        source = ROOT / "source"
        if not source.exists():
            shutil.copytree(ROOT.parent / "fft_noise_demo/source", source)
        output = ROOT / "libfft.so"
        if not output.exists():
            subprocess.run(["cc", "-O3", "-shared", "-fPIC", "-march=native", "-I", str(source),
                            str(source / "fft.c"), str(source / "fpr.c"), "-lm", "-o", str(output)], check=True)
        self.lib = ct.CDLL(str(output))
        self.forward = self.lib.falcon_inner_FFT
        self.inverse = self.lib.falcon_inner_iFFT
        for fun in (self.forward, self.inverse):
            fun.argtypes = [ct.POINTER(ct.c_double), ct.c_uint]
            fun.restype = None
        self.matrix = np.column_stack([self.fft(row) for row in np.eye(N)]) / 16
        assert np.max(np.abs(self.matrix.T @ self.matrix - np.eye(N))) < 2e-14

    def fft(self, array):
        a = np.array(array, dtype=np.float64, copy=True)
        self.forward(a.ctypes.data_as(ct.POINTER(ct.c_double)), 9)
        return a

    def ifft(self, array):
        a = np.array(array, dtype=np.float64, copy=True)
        self.inverse(a.ctypes.data_as(ct.POINTER(ct.c_double)), 9)
        return a


def encode_bits(integer, fft):
    return np.unpackbits(np.concatenate([np.asarray(integer, dtype=np.int8).view(np.uint8),
                                        np.asarray(fft, dtype=np.float64).view(np.uint8)]), bitorder="little")


def noise(integer, fft, draws, p01, p10):
    bits = encode_bits(integer, fft)
    flipped = draws < np.where(bits, p10, p01)
    raw = np.packbits(bits ^ flipped, bitorder="little")
    return raw[:N].copy().view(np.int8), raw[N:].copy().view(np.uint64), flipped


def integer_posterior(observed, p01, p10):
    bit_obs = np.unpackbits(np.asarray(observed, dtype=np.int8).view(np.uint8)[:, None], axis=1, bitorder="little")
    alpha = math.log(p10 / (1 - p01))
    beta = math.log((1 - p10) * (1 - p01) / (p01 * p10))
    ll = LOG_PRIOR[None, :] + alpha * U8_BITS.sum(axis=1)[None, :] + beta * (bit_obs.astype(float) @ U8_BITS.T)
    weights = np.exp(ll - logsumexp(ll, axis=1)[:, None])
    mean = weights @ VALUES
    var = np.sum(weights * (VALUES[None, :] - mean[:, None])**2, axis=1)
    return ll, mean, var, VALUES[ll.argmax(axis=1)]


def exact_score(candidate, obs_int, obs_fft, p01, p10, transform):
    c = np.asarray(candidate, dtype=np.int8)
    truth_bits = encode_bits(c, transform.fft(c))
    read_bits = encode_bits(obs_int, obs_fft.view(np.float64))
    loglike = np.where(truth_bits, np.where(read_bits, math.log1p(-p10), math.log(p10)),
                       np.where(read_bits, math.log(p01), math.log1p(-p01))).sum()
    return float(loglike + LOG_PRIOR[c.astype(int) + 128].sum())


def coordinate_update(initial, q, linear, log_integer, sweeps=12):
    current = np.clip(np.rint(initial), -128, 127).astype(int)
    gradient = q @ current - linear
    diagonal = np.diag(q)
    used = 0
    for iteration in range(sweeps):
        changes = 0
        for i in range(N):
            field = diagonal[i] * current[i] - gradient[i]
            score = log_integer[i] + field * VALUES - .5 * diagonal[i] * VALUES**2
            chosen = int(VALUES[score.argmax()])
            difference = chosen - current[i]
            if difference:
                current[i] = chosen
                gradient += difference * q[:, i]
                changes += 1
        used = iteration + 1
        if not changes:
            break
    return current, used


def recover(obs_int, obs_fft, p01, p10, transform, top_bits=6):
    started = time.monotonic()
    log_integer, mi, vi, int_map = integer_posterior(obs_int, p01, p10)
    fp = float_posterior(obs_fft, p01, p10, 16 * math.sqrt(VAR_INT_PRIOR), top_bits=top_bits)
    mf, vf = fp["mean"] / 16, fp["var"] / 256
    weight_f = 1 / np.maximum(vf, 1e-8)
    weight_i = 1 / np.maximum(vi, 1e-5)
    b = transform.matrix
    q = b.T @ (weight_f[:, None] * b)
    linear = b.T @ (weight_f * mf)
    continuous = np.linalg.solve(q + np.diag(weight_i), linear + weight_i * mi)
    rounded = np.clip(np.rint(continuous), -128, 127).astype(int)
    optimized, sweeps = coordinate_update(rounded, q, linear, log_integer)
    # Also use the integer MAP as a second start, independent of the truth.
    optimized2, sweeps2 = coordinate_update(int_map, q, linear, log_integer)
    candidates = [int_map, rounded, optimized, optimized2]
    scores = [exact_score(v, obs_int, obs_fft, p01, p10, transform) for v in candidates]
    selected = candidates[int(np.argmax(scores))]
    return {"integer_map": int_map, "weighted_round": rounded, "coordinate": optimized,
            "joint": selected, "seconds": time.monotonic() - started, "scores": scores,
            "sweeps": [sweeps, sweeps2]}


def run(args):
    with threadpool_limits(limits=1):
        transform = Transform()
        rng = np.random.default_rng(args.seed)
        vectors = np.rint(rng.normal(0, SIGMA, size=(2 * args.pairs, N))).astype(np.int16)
        assert vectors.min() >= -128 and vectors.max() <= 127
        vectors = vectors.astype(np.int8)
        settings = [("asym", .001, p) for p in (.01, .05, .1)]
        settings += [("sym", p, p) for p in (.001, .01, .05, .1)]
        if args.quick:
            settings = settings[:3]
        truth_fft = np.array([transform.fft(a) for a in vectors])
        rows = []
        for kind, p01, p10 in settings:
            outputs = []
            for j, (a, z) in enumerate(zip(vectors, truth_fft)):
                draws = np.random.default_rng(np.random.SeedSequence([args.seed, 999, j])).random(72 * N)
                observed_i, observed_f, flips = noise(a, z, draws, p01, p10)
                found = recover(observed_i, observed_f, p01, p10, transform, args.top_bits)
                with np.errstate(all="ignore"):
                    inverse = np.rint(transform.ifft(observed_f.view(np.float64)))
                estimates = {"raw_integer": observed_i, "inverse_fft": inverse}
                estimates.update({k: found[k] for k in ("integer_map", "weighted_round", "coordinate", "joint")})
                errors = {k: int(np.count_nonzero(v != a)) for k, v in estimates.items()}
                fi = flips[:8*N].reshape(N, 8)
                ff = flips[8*N:].reshape(N, 64)
                entry = {"sample": j, "errors": errors, "seconds": found["seconds"],
                         "intact_integer": int((~fi.any(axis=1)).sum()),
                         "intact_float": int((~ff.any(axis=1)).sum()),
                         "intact_prefix20": int((~ff[:, 44:].any(axis=1)).sum()),
                         "scores": found["scores"], "sweeps": found["sweeps"]}
                outputs.append(entry)
                print(kind, p01, p10, j, errors, round(found["seconds"],3), flush=True)
            names = list(outputs[0]["errors"])
            summary = {k: {"vector_success": sum(x["errors"][k] == 0 for x in outputs),
                           "pair_success": sum(outputs[i]["errors"][k] == 0 and outputs[i+1]["errors"][k] == 0 for i in range(0,len(outputs),2)),
                           "coefficient_accuracy": 1 - sum(x["errors"][k] for x in outputs)/(len(outputs)*N)} for k in names}
            row = {"kind": kind, "p01": p01, "p10": p10, "summary": summary,
                   "samples": outputs, "mean_seconds": np.mean([x["seconds"] for x in outputs])}
            rows.append(row)
            result = {"n": N, "sigma_before_rounding": SIGMA, "integer_prior_variance": VAR_INT_PRIOR,
                      "seed": args.seed, "pairs": args.pairs, "top_bits": args.top_bits,
                      "coefficient_min": int(vectors.min()), "coefficient_max": int(vectors.max()),
                      "empirical_mean": float(vectors.mean()), "empirical_std": float(vectors.std()), "rows": rows}
            (ROOT / args.output).write_text(json.dumps(result, indent=2))
        np.savez_compressed(ROOT / args.output.replace('.json', '_data.npz'), coefficients=vectors, fft=truth_fft)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--pairs", type=int, default=20)
    p.add_argument("--seed", type=int, default=51235001)
    p.add_argument("--top-bits", type=int, default=6)
    p.add_argument("--output", default="results.json")
    p.add_argument("--quick", action="store_true")
    run(p.parse_args())
