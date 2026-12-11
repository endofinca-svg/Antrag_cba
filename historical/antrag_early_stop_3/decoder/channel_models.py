"""Bit channels for the complete 59,392-byte native Antrag-512 secret_key.

Decoder-facing corrupt_key returns observations only. Truth-based counts are
separate. The cacheline mixture preserves each directional bit-error marginal.
"""
from __future__ import annotations

import numpy as np

N = 512
INTEGER_NAMES = ("f", "g", "F", "G")
CACHE_NAMES = ("b10", "b11", "b20", "b21", "GSO_b10", "GSO_b11",
               "GSO_b20", "GSO_b21", "beta10", "beta11", "beta20",
               "beta21", "sigma1", "sigma2")
INTEGER_BYTES = 4 * N
TOTAL_BYTES = INTEGER_BYTES + 14 * N * 8
OFFSETS = {**{name: i * N for i, name in enumerate(INTEGER_NAMES)},
           **{name: INTEGER_BYTES + i * N * 8 for i, name in enumerate(CACHE_NAMES)}}


def _validate(p01, p10, model, rho, line_bytes, alignment_offset):
    if not 0 < p01 < 1 or not 0 < p10 < 1:
        raise ValueError("This experiment requires 0 < p01,p10 < 1")
    if model not in ("independent", "cacheline"):
        raise ValueError("model must be independent or cacheline")
    if not 0 <= rho <= 1 or line_bytes <= 0:
        raise ValueError("rho must be in [0,1] and line_bytes positive")
    if not 0 <= alignment_offset < line_bytes:
        raise ValueError("alignment_offset must be in [0,line_bytes)")


def encode_key(coefficients, caches):
    """Return bytes in the verified little-endian C struct layout.

    caches may be binary64 values or uint64 raw words, preserving all bit patterns.
    """
    a = np.ascontiguousarray(coefficients, dtype=np.int8)
    if a.shape != (4, N):
        raise ValueError("coefficients must have shape (4,512)")
    x = np.asarray(caches)
    if x.shape != (14, N):
        raise ValueError("caches must have shape (14,512)")
    if x.dtype.kind == "u" and x.dtype.itemsize == 8:
        x = np.ascontiguousarray(x, dtype="<u8")
    else:
        x = np.ascontiguousarray(x, dtype="<f8")
    raw = np.concatenate((a.view(np.uint8).ravel(), x.view(np.uint8).ravel()))
    assert raw.shape == (TOTAL_BYTES,)
    return raw


def decode_key(raw):
    """Return an int8 coefficient array and raw uint64 cache words."""
    raw = np.asarray(raw, dtype=np.uint8)
    if raw.shape != (TOTAL_BYTES,):
        raise ValueError("raw secret key must contain 59392 bytes")
    coefficients = raw[:INTEGER_BYTES].copy().view(np.int8).reshape(4, N)
    words = raw[INTEGER_BYTES:].copy().view("<u8").reshape(14, N)
    return coefficients, words


def channel_uniforms(byte_count, seed, model="independent", rho=.5,
                     line_bytes=64, alignment_offset=0):
    """Uniform thresholds with a shared-U mixture within modeled cache lines.

    The independent field is shared across models. Each model's field is also
    independent of p01,p10, permitting paired/nested severities using one seed.
    A Sequence seed is accepted by numpy SeedSequence and saved by the runner.
    """
    if model not in ("independent", "cacheline"):
        raise ValueError("unknown model")
    if not 0 <= rho <= 1 or line_bytes <= 0 or not 0 <= alignment_offset < line_bytes:
        raise ValueError("invalid line parameters")
    streams = np.random.SeedSequence(seed).spawn(3)
    independent = np.random.default_rng(streams[0]).random(byte_count * 8)
    if model == "independent" or rho == 0:
        return independent
    line_bits = line_bytes * 8
    line_index = (np.arange(byte_count * 8) + alignment_offset * 8) // line_bits
    count = int(line_index[-1]) + 1 if byte_count else 0
    shared_line = np.random.default_rng(streams[1]).random(count) < rho
    shared_u = np.random.default_rng(streams[2]).random(count)
    return np.where(shared_line[line_index], shared_u[line_index], independent)


def corrupt_bytes(clean_bytes, p01, p10, seed, model="independent", rho=.5,
                  line_bytes=64, alignment_offset=0):
    _validate(p01, p10, model, rho, line_bytes, alignment_offset)
    raw = np.asarray(clean_bytes, dtype=np.uint8)
    if raw.ndim != 1:
        raise ValueError("raw byte array must be one-dimensional")
    bits = np.unpackbits(raw, bitorder="little")
    uniform = channel_uniforms(len(raw), seed, model, rho, line_bytes, alignment_offset)
    flipped = uniform < np.where(bits, p10, p01)
    return np.packbits(bits ^ flipped, bitorder="little")


def corrupt_key(coefficients, caches, p01, p10, seed, model="independent", rho=.5,
                line_bytes=64, alignment_offset=0):
    """Observe a key through the channel; no truth/mask is returned to a decoder."""
    raw = corrupt_bytes(encode_key(coefficients, caches), p01, p10, seed,
                        model, rho, line_bytes, alignment_offset)
    return decode_key(raw)


def byte_log_likelihood(candidate_bytes, observed_bytes, p01, p10,
                        model="independent", rho=.5, line_bytes=64,
                        alignment_offset=0, valid_bitmask=None):
    """Exact whole-observation log likelihood for either specified channel.

    For a shared line U must satisfy all flipped U<p_i and unflipped U>=p_i
    inequalities. Its probability is the length of their interval intersection.
    A line's mixture is computed in log space, without multiplying tiny products.
    Partial first/last lines and masked bits are correctly marginalized. A mask
    may be len(bytes) uint8 bytes (one mask bit per bit), or len(bytes)*8 booleans
    in little-endian bit order. True/1 retains a bit, False/0 ignores it.
    """
    _validate(p01, p10, model, rho, line_bytes, alignment_offset)
    clean = np.asarray(candidate_bytes, dtype=np.uint8)
    read = np.asarray(observed_bytes, dtype=np.uint8)
    if clean.ndim != 1 or clean.shape != read.shape:
        raise ValueError("byte arrays must be one-dimensional and equally sized")
    if clean.size == 0:
        return 0.
    bits = np.unpackbits(clean, bitorder="little")
    flipped = np.unpackbits(clean ^ read, bitorder="little").astype(bool)
    if valid_bitmask is None:
        valid = np.ones(len(bits), dtype=bool)
    else:
        mask = np.asarray(valid_bitmask)
        if mask.shape == clean.shape:
            valid = np.unpackbits(mask.astype(np.uint8), bitorder="little").astype(bool)
        elif mask.shape == bits.shape:
            valid = mask.astype(bool)
        else:
            raise ValueError("valid_bitmask must contain one byte per byte or one boolean per bit")
    probability = np.where(bits, p10, p01)
    bit_log_likelihood = np.where(valid, np.where(flipped, np.log(probability),
                                                 np.log1p(-probability)), 0.)
    if model == "independent" or rho == 0:
        return float(bit_log_likelihood.sum())
    line_bits = line_bytes * 8
    # The first observed bit can be in the middle of a physical cache line.
    first_length = line_bits - alignment_offset * 8
    boundaries = np.r_[0, np.arange(first_length, len(bits), line_bits)]
    independent_log = np.add.reduceat(bit_log_likelihood, boundaries)
    upper = np.minimum.reduceat(np.where(flipped & valid, probability, 1.), boundaries)
    lower = np.maximum.reduceat(np.where(~flipped & valid, probability, 0.), boundaries)
    length = np.maximum(0., upper - lower)
    with np.errstate(divide="ignore"):
        shared_log = np.log(length)
        if rho == 1:
            return float(shared_log.sum())
        mixture_log = np.logaddexp(np.log1p(-rho) + independent_log,
                                   np.log(rho) + shared_log)
    return float(mixture_log.sum())


def key_log_likelihood(coefficients, caches, observed_coefficients,
                       observed_cache_words, p01, p10, model="independent",
                       rho=.5, line_bytes=64, alignment_offset=0,
                       ignore_low_bits=16, valid_bitmask=None):
    """Likelihood of full integers and retained high bits of all float words.

    The default ignores each float's low 16 fraction bits to tolerate small
    implementation rounding differences. Set ignore_low_bits=0 for all 64 bits.
    An explicit valid_bitmask replaces this default constructed mask completely.
    """
    if not 0 <= ignore_low_bits <= 63:
        raise ValueError("ignore_low_bits must be between 0 and 63")
    if valid_bitmask is None:
        float_mask = np.full(14*N, np.uint64(0xffffffffffffffff) << np.uint64(ignore_low_bits), dtype="<u8")
        valid_bitmask = np.concatenate((np.full(INTEGER_BYTES, 255, dtype=np.uint8),
                                        float_mask.view(np.uint8)))
    return byte_log_likelihood(encode_key(coefficients, caches),
                               encode_key(observed_coefficients, observed_cache_words),
                               p01, p10, model, rho, line_bytes, alignment_offset,
                               valid_bitmask)


def audit_channel(coefficients, caches, observed_coefficients, observed_cache_words):
    """Truth-dependent statistics for evaluation only; never call in decoding."""
    before = encode_key(coefficients, caches)
    after = encode_key(observed_coefficients, observed_cache_words)
    true_bits = np.unpackbits(before, bitorder="little")
    changed = np.unpackbits(before ^ after, bitorder="little").astype(bool)
    zero = true_bits == 0
    result = {"zero_bits": int(zero.sum()), "one_bits": int((~zero).sum()),
              "flips_01": int(np.sum(changed & zero)),
              "flips_10": int(np.sum(changed & ~zero)),
              "observed_p01": float(changed[zero].mean()),
              "observed_p10": float(changed[~zero].mean()),
              "fields": {}}
    for name, offset in OFFSETS.items():
        size = N if name in INTEGER_NAMES else 8*N
        xor = before[offset:offset+size] ^ after[offset:offset+size]
        bit_flips = np.unpackbits(xor, bitorder="little")
        width = 8 if name in INTEGER_NAMES else 64
        result["fields"][name] = {"flips": int(bit_flips.sum()),
                                   "intact_words": int(np.sum(~bit_flips.reshape(N,width).any(axis=1)))}
    result["nonfinite_float_reads"] = int(np.sum(~np.isfinite(np.asarray(observed_cache_words).view(np.float64))))
    return result


def theoretical_flip_correlation(pa, pb, rho=.5):
    return float(rho * (min(pa, pb) - pa*pb) /
                 np.sqrt(pa*(1-pa)*pb*(1-pb)))
