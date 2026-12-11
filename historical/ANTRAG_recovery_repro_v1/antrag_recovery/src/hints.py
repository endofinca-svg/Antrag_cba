"""Byte-exact asymmetric-channel hints and public-key erasure completion.

No recovery routine receives ground-truth coefficients. The likelihood assumes
independent flips *conditional on each source byte*, but does not assume the
secret coefficients themselves are independent. Posterior confidences use a
one-coordinate marginal prior and therefore are not certificates.
"""
from __future__ import annotations
import numpy as np

VALUES = np.arange(-128, 128, dtype=np.int64)
BITS = ((VALUES % 256)[:, None] >> np.arange(8)) & 1


def noise_bytes(x, p10, p01, rng):
    """Independent flips on the actual 8-bit two's-complement representation."""
    x = np.asarray(x, dtype=np.int8)
    b = ((x.view(np.uint8)[..., None] >> np.arange(8)) & 1).astype(bool)
    u = rng.random(b.shape)
    damaged = np.logical_xor(b, u < np.where(b, p10, p01))
    return np.sum(damaged.astype(np.uint16) << np.arange(8), axis=-1).astype(np.uint8).view(np.int8)


def prior_from_training(x, mode='empirical', pseudocount=0.5):
    """Full int8 prior; smoothing prevents truth-dependent support truncation."""
    x = np.asarray(x, dtype=np.int64).ravel()
    if mode == 'empirical':
        p = np.bincount(x + 128, minlength=256).astype(float) + pseudocount
    elif mode == 'gaussian':
        variance = float(np.mean(x.astype(float) ** 2))
        p = np.exp(np.maximum(-VALUES.astype(float) ** 2 / (2 * variance), -700.))
    elif mode == 'uniform':
        p = np.ones(256)
    else:
        raise ValueError(mode)
    return p / p.sum()


def posterior_table(prior, p10, p01):
    """Rows indexed by observed unsigned byte, columns by source value+128."""
    prior = np.asarray(prior, dtype=float)
    if np.any(prior <= 0):
        raise ValueError('Use a positive prior on the full int8 domain')
    table = np.empty((256, 256), dtype=float)
    with np.errstate(divide='ignore'):
        for y in range(256):
            obs = (y >> np.arange(8)) & 1
            probs = np.where(BITS, np.where(obs, 1-p10, p10), np.where(obs, p01, 1-p01))
            logp = np.log(probs).sum(axis=1) + np.log(prior)
            if np.all(~np.isfinite(logp)):
                raise ValueError('Impossible observation with no posterior')
            row = np.exp(logp - np.max(logp))
            table[y] = row / row.sum()
    return table


def decode_marginals(y, table):
    rows = table[np.asarray(y, dtype=np.int8).view(np.uint8)]
    index = np.argmax(rows, axis=-1)
    values = VALUES[index]
    confidence = np.take_along_axis(rows, index[..., None], axis=-1)[..., 0]
    return values, confidence


def negacyclic_matrix(h, q):
    h = np.asarray(h, dtype=np.int64)
    n = len(h)
    delta = np.arange(n)[:, None] - np.arange(n)[None, :]
    return np.where(delta >= 0, h[delta % n], -h[delta % n]) % q


def solve_modular_overdetermined(a, b, q):
    """Gauss-Jordan over F_q; return (status, solution, rank).

    status is unique/inconsistent/underdetermined. No short-vector or prior
    assumption is used; input q must be prime. A unique solution is centered.
    """
    a = np.asarray(a, dtype=np.int64)
    b = np.asarray(b, dtype=np.int64)
    m, d = a.shape
    if d == 0:
        return ('unique', np.empty(0, dtype=np.int64), 0) if np.all(b % q == 0) else ('inconsistent', None, 0)
    aug = np.column_stack((a % q, b % q))
    pivot_columns = []
    rank = 0
    for col in range(d):
        pivots = np.flatnonzero(aug[rank:, col])
        if not len(pivots):
            continue
        pivot = rank + int(pivots[0])
        if pivot != rank:
            aug[[rank, pivot]] = aug[[pivot, rank]]
        aug[rank, col:] = (aug[rank, col:] * pow(int(aug[rank, col]), -1, q)) % q
        factors = aug[:, col].copy()
        factors[rank] = 0
        aug[:, col:] = (aug[:, col:] - factors[:, None] * aug[rank, col:][None, :]) % q
        pivot_columns.append(col)
        rank += 1
        if rank == m:
            break
    if np.any(np.all(aug[:, :d] == 0, axis=1) & (aug[:, d] != 0)):
        return 'inconsistent', None, rank
    if rank < d:
        return 'underdetermined', None, rank
    result = np.zeros(d, dtype=np.int64)
    result[np.array(pivot_columns)] = aug[:rank, d]
    result = (result + q//2) % q - q//2
    return 'unique', result, rank


def complete_from_hints(h, known, values, q=12289, matrix=None):
    """Public-key completion of x=(f,g), with hints treated as hypotheses.

    Returns no candidate if equations are inconsistent, underdetermined or
    require a coefficient outside int8. A wrong hypothesis may pass these
    checks, so a caller must still verify signature usability/annular bounds.
    """
    n = len(h)
    known = np.asarray(known, dtype=bool)
    values = np.asarray(values, dtype=np.int64)
    if known.shape != (2*n,) or values.shape != (2*n,):
        raise ValueError('Expected f||g arrays of length 2*n')
    H = negacyclic_matrix(h, q) if matrix is None else matrix
    kf = np.flatnonzero(known[:n])
    uf = np.flatnonzero(~known[:n])
    kg = np.flatnonzero(known[n:])
    if len(uf) > len(kg):
        return {'status':'underdetermined', 'rank':None, 'candidate':None, 'unknown':int(2*n-known.sum())}
    rhs = (values[n+kg] - H[np.ix_(kg, kf)] @ values[kf]) % q
    status, f_unknown, rank = solve_modular_overdetermined(H[np.ix_(kg, uf)], rhs, q)
    result = {'status':status, 'rank':rank, 'candidate':None, 'unknown':int(2*n-known.sum())}
    if status != 'unique':
        return result
    f = values[:n].copy()
    f[uf] = f_unknown
    g = (H @ f + q//2) % q - q//2
    candidate = np.concatenate((f,g))
    if np.any(candidate < -128) or np.any(candidate > 127):
        result['status'] = 'outside_int8'
        return result
    if np.any(candidate[known] != values[known]):
        raise AssertionError('Internal hint consistency failure')
    result['candidate'] = candidate
    return result


def wilson_interval(k, n, z=1.959963984540054):
    if n == 0:
        return [None,None]
    p=k/n
    denominator=1+z*z/n
    center=(p+z*z/(2*n))/denominator
    half=z*((p*(1-p)/n+z*z/(4*n*n))**.5)/denominator
    return [max(0.,center-half),min(1.,center+half)]
