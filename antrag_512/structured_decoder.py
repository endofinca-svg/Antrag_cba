"""Observation-only EC decoder using Antrag's duplicate and beta2 relations.

For each polynomial, observations contains ``base`` and ``copy`` uint64
arrays.  ``beta`` mode also accepts ``beta2`` and the numeric ``beta_scale``:
12289 for f/beta21, -12289 for g/beta20. Thus beta_scale * beta2 = FFT(poly)
in exact arithmetic.  It is a numeric relation, NOT bit equality.

Duplicate observations are fused exactly at the independent bit-channel
level, then use the same scalar quadrature approximation as the frozen
baseline. beta2 is a separate EC site with a floating-roundoff variance floor.
Candidate ranking compares only a configurable high prefix of float words.
All integer bit likelihoods and the rounded-normal prior are retained.

This file never accepts the true key, clean cache, or error locations.
"""
import math
import time

import numpy as np
from scipy.special import expit

from experiment import VAR_INT_PRIOR, LOG_PRIOR, integer_posterior
from float_posterior import _log_channel
from iterative import _integer_moments, _fourier_moments, _extrinsic


def repeated_float_nodes(observations, p01, p10, sigma, top_bits=6):
    """Quadrature after multiplying the bit likelihoods of exact copies.

The lower-bit posterior is computed with a uniform bit prior and all
observations, rather than by choosing a majority bit. This assumes independent
read errors between copies; under correlated noise it is a mismatched decoder.
"""
    words = np.asarray(observations, dtype=np.uint64)
    if words.ndim == 1:
        words = words[None, :]
    if words.ndim != 2:
        raise ValueError('observations must have shape (copies, words)')
    count = words.shape[1]
    center = int(np.floor(np.log2(sigma)))
    exponents = np.arange(max(-1022, center-40), min(1023, center+6)+1)
    scales = np.exp2(exponents.astype(float))
    high = np.arange(1 << top_bits, dtype=np.uint64)
    bottom_count = 52-top_bits
    shifts = np.arange(bottom_count, dtype=np.uint64)
    low = (words[:, :, None] >> shifts) & np.uint64(1)
    log_odds = np.where(low == 0, np.log(p10/(1-p01)),
                        np.log((1-p10)/p01)).sum(axis=0)
    prob = expit(log_odds)
    bit_weights = np.exp2(shifts.astype(float)-52)
    low_mean = prob @ bit_weights
    low_var = (prob*(1-prob)) @ (bit_weights**2)
    absolute_nodes = scales[None, :, None]*(1+high[None, None, :]/(1 << top_bits)+low_mean[:, None, None])
    absolute_var = np.broadcast_to(scales[None, :, None]**2*low_var[:, None, None], absolute_nodes.shape)
    exp_log = np.zeros((count, len(exponents)))
    high_log = np.zeros((count, len(high)))
    sign_log = np.zeros((count, 2))
    for word in words:
        exp_log += _log_channel((exponents+1023).astype(np.uint64)[None, :],
                                ((word >> np.uint64(52)) & np.uint64(2047))[:, None],
                                11, p01, p10)
        high_log += _log_channel(high[None, :],
                                 ((word >> np.uint64(bottom_count)) & np.uint64((1 << top_bits)-1))[:, None],
                                 top_bits, p01, p10)
        sign_log += _log_channel(np.array([0, 1], dtype=np.uint64)[None, :],
                                 (word >> np.uint64(63))[:, None], 1, p01, p10)
    absolute_log = exp_log[:, :, None]+high_log[:, None, :]+np.log(scales)[None, :, None]-top_bits*np.log(2)
    return {
        'nodes': np.stack((absolute_nodes, -absolute_nodes), axis=1).reshape(count, -1),
        'within_var': np.stack((absolute_var, absolute_var), axis=1).reshape(count, -1),
        'log_measure': (absolute_log[:, None, :, :]+sign_log[:, :, None, None]).reshape(count, -1),
    }


def prefix_channel_score(predicted, observed, p01, p10, prefix_bits=48):
    """Score high float-word bits; no assumptions about low-bit identity."""
    if not 12 <= prefix_bits <= 64:
        raise ValueError('prefix_bits must be between 12 and 64')
    pred = np.asarray(predicted, dtype=np.float64).view(np.uint64)
    obs = np.asarray(observed, dtype=np.uint64)
    shift = np.uint64(64-prefix_bits)
    return float(_log_channel(pred >> shift, obs >> shift, prefix_bits, p01, p10).sum())


def structured_score(candidate, obs_int, observations, p01, p10, transform,
                     mode='beta', prefix_bits=48):
    c = np.asarray(candidate, dtype=np.int8)
    score = float(_log_channel(c.view(np.uint8).astype(np.uint64),
                               np.asarray(obs_int, dtype=np.int8).view(np.uint8).astype(np.uint64),
                               8, p01, p10).sum() + LOG_PRIOR[c.astype(int)+128].sum())
    z = transform.fft(c)
    score += prefix_channel_score(z, observations['base'], p01, p10, prefix_bits)
    if mode in ('duplicate', 'beta'):
        score += prefix_channel_score(z, observations['copy'], p01, p10, prefix_bits)
    if mode == 'beta':
        score += prefix_channel_score(z/float(observations['beta_scale']), observations['beta2'], p01, p10, prefix_bits)
    return score


def recover_structured(obs_int, observations, p01, p10, transform, mode='beta',
                       max_iter=20, top_bits=6, prefix_bits=48):
    """Recover one integer polynomial using base, duplicate, and beta2 sites.

Modes single/duplicate/beta provide ablations. The returned candidates depend
only on the observed words. Root-level code may apply joint ring-band,
odd-sum/public-key constraints or full re-expansion to the candidate lists.
"""
    if mode not in ('single', 'duplicate', 'beta'):
        raise ValueError('unsupported mode')
    start = time.monotonic()
    b = transform.matrix
    n = b.shape[0]
    sig = 16*math.sqrt(VAR_INT_PRIOR)
    log_integer, initial_mean, initial_variance, int_map = integer_posterior(obs_int, p01, p10)
    direct_reads = [observations['base']]
    if mode in ('duplicate', 'beta'):
        direct_reads.append(observations['copy'])
    direct = repeated_float_nodes(direct_reads, p01, p10, sig, top_bits)
    direct['nodes'] /= 16
    direct['within_var'] /= 256
    sites = [direct]
    if mode == 'beta':
        scale = float(observations['beta_scale'])
        beta = repeated_float_nodes([observations['beta2']], p01, p10, sig/abs(scale), top_bits)
        beta['nodes'] *= scale/16
        beta['within_var'] *= scale*scale/256
        # Conservative real-domain roundoff slack: ~5e-11 original FFT units
        # near its typical scale. This does not assume re-expanded bit equality.
        beta['within_var'] += (2**-40 * np.maximum(np.abs(beta['nodes']), sig/16))**2
        sites.append(beta)
    # Each site contains a scalar-precision Gaussian message to z = B x.
    site_precisions = np.zeros(len(sites))
    site_naturals = np.zeros((len(sites), n))
    integer_precision = 1/max(float(initial_variance.mean()), 1e-8)
    integer_natural = integer_precision*(b @ initial_mean)
    previous_mean = initial_mean.copy()
    stable_count = 0
    candidates = [int_map.copy()]
    scores = [structured_score(int_map, obs_int, observations, p01, p10, transform, mode, prefix_bits)]
    seen = {np.asarray(int_map, dtype=np.int8).tobytes()}
    history = []
    for iteration in range(max_iter):
        total_p = integer_precision+site_precisions.sum()
        total_h = integer_natural+site_naturals.sum(axis=0)
        updates = []
        skipped = []
        posterior_variances = []
        for index, site in enumerate(sites):
            incoming_p = total_p-site_precisions[index]
            incoming_h = total_h-site_naturals[index]
            mean, variance = _fourier_moments(site['nodes'], site['within_var'], site['log_measure'], incoming_p, incoming_h)
            posterior_variances.append(float(variance.mean()))
            proposal = _extrinsic(mean, variance, incoming_p, incoming_h)
            updates.append(proposal)
            if proposal is None:
                skipped.append(index)
        for index, update in enumerate(updates):
            if update is not None:
                p, h = update
                site_precisions[index] = .5*site_precisions[index]+.5*p
                site_naturals[index] = .5*site_naturals[index]+.5*h
        float_p = float(site_precisions.sum())
        if float_p <= 0:
            history.append({'iteration': iteration+1, 'status': 'nonpositive_all_float_precision', 'skipped_sites': skipped})
            break
        float_h = b.T @ site_naturals.sum(axis=0)
        x_mean, x_var, mode_x = _integer_moments(log_integer, float_p, float_h)
        rounded = np.clip(np.rint(x_mean), -128, 127).astype(int)
        for candidate in (mode_x, rounded):
            encoded = np.asarray(candidate, dtype=np.int8).tobytes()
            if encoded not in seen:
                seen.add(encoded)
                candidates.append(candidate.copy())
                scores.append(structured_score(candidate, obs_int, observations, p01, p10, transform, mode, prefix_bits))
        change = float(np.linalg.norm(x_mean-previous_mean)/math.sqrt(n))
        previous_mean = x_mean
        row = {'iteration': iteration+1, 'status': 'updated',
               'integer_variance': float(x_var.mean()), 'rms_mean_change': change,
               'site_precisions': site_precisions.tolist(), 'site_posterior_variances': posterior_variances,
               'skipped_sites': skipped, 'best_score': max(scores)}
        proposal = _extrinsic(x_mean, x_var, float_p, float_h)
        if proposal is None:
            row['status'] = 'nonpositive_integer_precision'
            history.append(row)
            break
        p, h = proposal
        integer_precision = .5*integer_precision+.5*p
        integer_natural = .5*integer_natural+.5*(b @ h)
        history.append(row)
        stable_count = stable_count+1 if change < 1e-7 else 0
        if stable_count >= 3:
            break
    best = int(np.argmax(scores))
    return {'candidate': candidates[best], 'candidates': candidates, 'scores': scores,
            'integer_map': int_map, 'history': history, 'seconds': time.monotonic()-start,
            'mode': mode, 'prefix_bits': prefix_bits,
            'method': 'duplicate-bit-likelihood + independent beta2 numerical-relation EC sites'}
