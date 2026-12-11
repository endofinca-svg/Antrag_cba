"""Approximate scalar Bayesian decoding of bit-corrupted IEEE binary64 words.

The prior for the original real value is N(0, sigma**2).  Sign, exponent and
the highest ``top_bits`` fraction bits are enumerated.  The remaining fraction
bits use their exact bit-channel posterior under a locally uniform prior.
Gaussian density is evaluated at that conditional fraction mean, making this
a quadrature approximation, not an exact posterior for binary64 FFT outputs.

All inputs are observed uint64 words.  No ground truth is accepted.
"""

import numpy as np
from scipy.special import logsumexp


def _log_channel(candidate, observed, bits, p01, p10):
    """Return log P(observed | candidate), including unchanged bits."""
    candidate = np.asarray(candidate, dtype=np.uint64)
    observed = np.asarray(observed, dtype=np.uint64)
    overlap = np.bitwise_count(candidate & observed).astype(float)
    original_ones = np.bitwise_count(candidate).astype(float)
    observed_ones = np.bitwise_count(observed).astype(float)
    n10 = original_ones - overlap
    n01 = observed_ones - overlap
    n00 = bits - overlap - n10 - n01
    return (n00 * np.log1p(-p01) + n01 * np.log(p01)
            + n10 * np.log(p10) + overlap * np.log1p(-p10))


def float_likelihood_nodes(observed_uint64, p01, p10, sigma, top_bits=6):
    """Expose scalar likelihood quadrature for an externally supplied prior.

    Arrays have shape (number_of_words, 2 * number_of_exponents * 2**top_bits).
    ``log_measure`` includes all sign/exponent/top-fraction channel factors and
    bin width. The omitted lower-fraction evidence is constant across bins.
    ``nodes`` and ``within_var`` are the lower-bit channel conditional moments
    in each bin under a locally uniform prior. Bounds delimit that same bin.

    To fuse a Gaussian N(mu, v), an approximate mixture weight is
    log_measure + log N(mu; nodes, v + within_var), and the conditional Gaussian
    component has mean (v*nodes + within_var*mu)/(v+within_var) and variance
    v*within_var/(v+within_var). This treats a discrete, often multimodal
    lower-bit distribution as Gaussian, so very narrow EP updates need care.
    """
    if not (0 < p01 < 1 and 0 < p10 < 1):
        raise ValueError("Flip probabilities must lie strictly between 0 and 1")
    if not np.isfinite(sigma) or sigma <= 0 or not (2 <= top_bits <= 10):
        raise ValueError("Invalid sigma or top_bits")
    words = np.asarray(observed_uint64, dtype=np.uint64).reshape(-1)
    number = len(words)
    center = int(np.floor(np.log2(sigma)))
    exponents = np.arange(max(-1022, center - 40), min(1023, center + 6) + 1)
    scales = np.exp2(exponents.astype(float))
    high = np.arange(1 << top_bits, dtype=np.uint64)
    bottom_count = 52 - top_bits
    observed_sign = words >> np.uint64(63)
    observed_exp = (words >> np.uint64(52)) & np.uint64(2047)
    observed_high = (words >> np.uint64(bottom_count)) & np.uint64((1 << top_bits) - 1)
    shifts = np.arange(bottom_count, dtype=np.uint64)
    low_observed = (words[:, None] >> shifts) & np.uint64(1)
    probability_low_one = np.where(low_observed == 0,
                                  p10 / (1 - p01 + p10),
                                  (1 - p10) / (p01 + 1 - p10))
    weights = np.exp2(shifts.astype(float) - 52)
    low_mean = probability_low_one @ weights
    low_var = (probability_low_one * (1 - probability_low_one)) @ (weights ** 2)
    fraction = 1 + high[None, :].astype(float)/(1 << top_bits) + low_mean[:, None]
    absolute_nodes = scales[None, :, None] * fraction[:, None, :]
    abs_var = np.broadcast_to((scales[None, :] ** 2 * low_var[:, None])[:, :, None], absolute_nodes.shape)
    lower = np.broadcast_to(scales[None, :, None] * (1 + high[None, None, :]/(1 << top_bits)), absolute_nodes.shape)
    upper = lower + scales[None, :, None] / (1 << top_bits)
    exponent_log = _log_channel((exponents + 1023).astype(np.uint64)[None, :],
                                observed_exp[:, None], 11, p01, p10)
    high_log = _log_channel(high[None, :], observed_high[:, None], top_bits, p01, p10)
    absolute_log = exponent_log[:, :, None] + high_log[:, None, :] + np.log(scales)[None, :, None] - top_bits*np.log(2)
    sign_log = _log_channel(np.array([0, 1], dtype=np.uint64)[None, :], observed_sign[:, None], 1, p01, p10)
    return {
        "nodes": np.stack((absolute_nodes, -absolute_nodes), axis=1).reshape(number, -1),
        "within_var": np.stack((abs_var, abs_var), axis=1).reshape(number, -1),
        "log_measure": (absolute_log[:, None, :, :] + sign_log[:, :, None, None]).reshape(number, -1),
        "lower": np.stack((lower, -upper), axis=1).reshape(number, -1),
        "upper": np.stack((upper, -lower), axis=1).reshape(number, -1),
    }


def float_posterior(observed_uint64, p01, p10, sigma, top_bits=6):
    """Return approximate posterior moments and leading bin hypotheses.

    ``mean`` and ``var`` have the input shape. ``map_value`` is the conditional
    mean of the most probable sign/exponent/top-fraction bin. ``map_weight``
    is that bin's posterior mass, not the probability of an intact 64-bit word.
    ``top_values``, ``top_weights``, and ``top_variances`` append an axis of
    length four for the leading signed bins.

    The exponent range retains values between roughly sigma*2**-40 and
    sigma*2**6. Subnormals, signed zero, and infinities are not original-value
    candidates. Observed words of all bit patterns, including NaN, are valid.
    """
    if not (0 < p01 < 1 and 0 < p10 < 1):
        raise ValueError("Flip probabilities must lie strictly between 0 and 1")
    if not np.isfinite(sigma) or sigma <= 0:
        raise ValueError("sigma must be finite and positive")
    if not (2 <= top_bits <= 10):
        raise ValueError("top_bits must be from 2 through 10")
    observed = np.asarray(observed_uint64, dtype=np.uint64)
    shape = observed.shape
    words = observed.reshape(-1)
    number = len(words)
    exponent_center = int(np.floor(np.log2(sigma)))
    exponents = np.arange(max(-1022, exponent_center - 40),
                          min(1023, exponent_center + 6) + 1)
    scales = np.exp2(exponents.astype(float))
    fraction_bins = np.arange(1 << top_bits, dtype=np.uint64)
    bottom_count = 52 - top_bits

    observed_sign = (words >> np.uint64(63)).astype(np.uint8)
    observed_exp = (words >> np.uint64(52)) & np.uint64(2047)
    observed_top = (words >> np.uint64(bottom_count)) & np.uint64((1 << top_bits) - 1)

    probability_one_if_zero = p10 / (1 - p01 + p10)
    probability_one_if_one = (1 - p10) / (p01 + 1 - p10)
    shifts = np.arange(bottom_count, dtype=np.uint64)
    observed_bottom = (words[:, None] >> shifts) & np.uint64(1)
    bottom_p1 = np.where(observed_bottom == 0,
                         probability_one_if_zero, probability_one_if_one)
    bit_weights = np.exp2(shifts.astype(float) - 52)
    bottom_mean = bottom_p1 @ bit_weights
    bottom_variance = (bottom_p1 * (1 - bottom_p1)) @ (bit_weights ** 2)

    exp_log = _log_channel((exponents + 1023).astype(np.uint64)[None, :],
                          observed_exp[:, None], 11, p01, p10)
    fraction_log = _log_channel(fraction_bins[None, :], observed_top[:, None],
                               top_bits, p01, p10)
    fraction_mean = (1 + fraction_bins[None, :].astype(float) / (1 << top_bits)
                     + bottom_mean[:, None])
    values = scales[None, :, None] * fraction_mean[:, None, :]
    within_variance = scales[None, :] ** 2 * bottom_variance[:, None]
    log_mass = (exp_log[:, :, None] + fraction_log[:, None, :]
                + np.log(scales)[None, :, None] - top_bits * np.log(2)
                - values ** 2 / (2 * sigma ** 2))
    log_normalizer = logsumexp(log_mass, axis=(1, 2), keepdims=True)
    mass = np.exp(log_mass - log_normalizer)
    absolute_mean = np.sum(mass * values, axis=(1, 2))
    absolute_second = np.sum(mass * (values ** 2 + within_variance[:, :, None]),
                             axis=(1, 2))

    negative_probability = np.where(observed_sign == 0,
                                     probability_one_if_zero, probability_one_if_one)
    sign_mean = 1 - 2 * negative_probability
    mean = absolute_mean * sign_mean
    variance = np.maximum(absolute_second - mean ** 2, 0)
    sign_probabilities = np.stack([1 - negative_probability, negative_probability], axis=1)

    flattened_mass = mass.reshape(number, -1)
    flattened_values = values.reshape(number, -1)
    signed_mass = (sign_probabilities[:, :, None] * flattened_mass[:, None, :]).reshape(number, -1)
    indices = np.argpartition(signed_mass, -4, axis=1)[:, -4:]
    selected_weights = np.take_along_axis(signed_mass, indices, axis=1)
    order = np.argsort(selected_weights, axis=1)[:, ::-1]
    indices = np.take_along_axis(indices, order, axis=1)
    selected_weights = np.take_along_axis(selected_weights, order, axis=1)
    absolute_indices = indices % flattened_mass.shape[1]
    selected_signs = np.where(indices < flattened_mass.shape[1], 1, -1)
    selected_values = np.take_along_axis(flattened_values, absolute_indices, axis=1) * selected_signs
    selected_exponents = absolute_indices // (1 << top_bits)
    selected_variances = np.take_along_axis(within_variance, selected_exponents, axis=1)

    return {
        "mean": mean.reshape(shape),
        "var": variance.reshape(shape),
        "map_value": selected_values[:, 0].reshape(shape),
        "map_weight": selected_weights[:, 0].reshape(shape),
        "top_values": selected_values.reshape(shape + (4,)),
        "top_weights": selected_weights.reshape(shape + (4,)),
        "top_variances": selected_variances.reshape(shape + (4,)),
        "sign_confidence": np.max(sign_probabilities, axis=1).reshape(shape),
        "exp_confidence": np.max(np.sum(mass, axis=2), axis=1).reshape(shape),
        "exponent_min": int(exponents.min()),
        "exponent_max": int(exponents.max()),
        "top_bits": top_bits,
    }
