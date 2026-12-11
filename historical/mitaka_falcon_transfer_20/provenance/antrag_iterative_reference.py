"""Scalar-precision expectation-consistent decoding of integer/FFT bit reads.

The integer factor contains the rounded-normal prior and byte channel exactly.
The Fourier factor uses float_likelihood_nodes and its low-fraction Gaussian
moment approximation. Messages carry extrinsic Gaussian information, so the
integer prior is not multiplied in again at each iteration. B = FFT / 16 is
orthogonal. Scalar precisions are an approximation to nonuniform coordinates.
No original coefficients, clean FFT, or flip masks are accepted.
"""
import math
import time

import numpy as np
from scipy.special import logsumexp

from experiment import VALUES, VAR_INT_PRIOR, exact_score, integer_posterior
from float_posterior import float_likelihood_nodes


def _integer_moments(log_integer, precision, natural_mean):
    log_weight = (log_integer + natural_mean[:, None] * VALUES[None, :]
                  - .5 * precision * VALUES[None, :] ** 2)
    weights = np.exp(log_weight - logsumexp(log_weight, axis=1)[:, None])
    mean = weights @ VALUES
    variance = np.sum(weights * (VALUES[None, :] - mean[:, None]) ** 2, axis=1)
    mode = VALUES[log_weight.argmax(axis=1)]
    return mean, variance, mode


def _fourier_moments(nodes, within_variance, log_measure, precision, natural_mean):
    prior_variance = 1 / precision
    prior_mean = natural_mean / precision
    total_variance = prior_variance + within_variance
    delta = nodes - prior_mean[:, None]
    log_weight = (log_measure - .5 * np.log(total_variance)
                  - .5 * delta ** 2 / total_variance)
    weights = np.exp(log_weight - logsumexp(log_weight, axis=1)[:, None])
    # Product of the external Gaussian and each quadrature component.
    component_mean = prior_mean[:, None] + prior_variance * delta / total_variance
    component_variance = prior_variance * within_variance / total_variance
    mean = np.sum(weights * component_mean, axis=1)
    variance = np.sum(weights * (component_variance
                       + (component_mean - mean[:, None]) ** 2), axis=1)
    return mean, variance


def _extrinsic(mean, variance, incoming_precision, incoming_natural):
    # A scalar divergence/variance matches the isotropic EC approximation.
    matched_variance = max(float(np.mean(variance)), 1e-10)
    outgoing_precision = 1 / matched_variance - incoming_precision
    if outgoing_precision <= 1e-8 or not np.isfinite(outgoing_precision):
        return None
    outgoing_natural = mean / matched_variance - incoming_natural
    # Cap information while preserving the proposed Gaussian mean.
    if outgoing_precision > 1e8:
        outgoing_natural *= 1e8 / outgoing_precision
        outgoing_precision = 1e8
    return outgoing_precision, outgoing_natural


def recover_iterative(obs_i, obs_f, p01, p10, transform, max_iter=20, top_bits=6):
    """Return observation-only candidates, diagnostic history, and exact ranking.

    Candidate selection uses the full 64-bit FFT likelihood and integer prior.
    The internal Gaussian factor approximation does not guarantee global MAP.
    Mixture moment matching can become inaccurate for narrow incoming priors.
    Negative extrinsic precision is skipped, and natural parameters use 0.5
    damping. Both safeguards, all floors, and iteration budget are fixed.
    """
    started = time.monotonic()
    b = transform.matrix
    log_integer, initial_mean, initial_variance, int_map = integer_posterior(obs_i, p01, p10)
    likelihood = float_likelihood_nodes(obs_f, p01, p10,
                                        16 * math.sqrt(VAR_INT_PRIOR), top_bits=top_bits)
    nodes = likelihood["nodes"] / 16
    within_variance = likelihood["within_var"] / 256
    log_measure = likelihood["log_measure"]
    # Release unused bin bounds and unnormalized copies before iterating.
    del likelihood

    precision_xy = 1 / max(float(initial_variance.mean()), 1e-8)
    natural_xy = precision_xy * (b @ initial_mean)
    precision_yx = 0.
    natural_yx = np.zeros(len(initial_mean))
    damping = .5
    candidates = [int_map.copy()]
    scores = [exact_score(int_map, obs_i, obs_f, p01, p10, transform)]
    history = []
    previous_mean = initial_mean.copy()
    seen = {np.asarray(int_map, dtype=np.int8).tobytes()}
    stable_count = 0
    for iteration in range(max_iter):
        z_mean, z_variance = _fourier_moments(
            nodes, within_variance, log_measure, precision_xy, natural_xy)
        proposed_yx = _extrinsic(z_mean, z_variance, precision_xy, natural_xy)
        if proposed_yx is None:
            history.append({"iteration": iteration + 1, "status": "nonpositive_fourier_precision",
                            "incoming_variance": 1 / precision_xy,
                            "posterior_variance": float(z_variance.mean())})
            break
        raw_precision, raw_natural = proposed_yx
        # Orthogonal B preserves scalar precision and transforms natural means.
        precision_yx = (1 - damping) * precision_yx + damping * raw_precision
        natural_yx = (1 - damping) * natural_yx + damping * (b.T @ raw_natural)
        x_mean, x_variance, x_mode = _integer_moments(log_integer, precision_yx, natural_yx)
        rounded = np.clip(np.rint(x_mean), -128, 127).astype(int)
        iteration_scores = []
        for candidate in (x_mode, rounded):
            encoded = np.asarray(candidate, dtype=np.int8).tobytes()
            if encoded not in seen:
                seen.add(encoded)
                candidates.append(candidate.copy())
                scores.append(exact_score(candidate, obs_i, obs_f, p01, p10, transform))
                iteration_scores.append(scores[-1])
        change = float(np.linalg.norm(x_mean - previous_mean) / math.sqrt(len(x_mean)))
        previous_mean = x_mean
        proposal_xy = _extrinsic(x_mean, x_variance, precision_yx, natural_yx)
        row = {"iteration": iteration + 1, "status": "updated",
               "integer_variance": float(x_variance.mean()),
               "fourier_variance": float(z_variance.mean()),
               "precision_xy": precision_xy, "precision_yx": precision_yx,
               "rms_mean_change": change, "new_candidate_scores": iteration_scores,
               "best_score": max(scores)}
        if proposal_xy is None:
            row["status"] = "nonpositive_integer_precision"
            history.append(row)
            break
        raw_precision, raw_natural = proposal_xy
        precision_xy = (1 - damping) * precision_xy + damping * raw_precision
        natural_xy = (1 - damping) * natural_xy + damping * (b @ raw_natural)
        history.append(row)
        stable_count = stable_count + 1 if change < 1e-7 else 0
        if stable_count >= 3:
            break
    selected = candidates[int(np.argmax(scores))]
    return {"candidate": selected, "joint": selected, "integer_map": int_map,
            "candidates": candidates, "history": history, "scores": scores,
            "seconds": time.monotonic() - started,
            "method": "scalar-precision damped EC with Gaussian low-fraction mixture"}
