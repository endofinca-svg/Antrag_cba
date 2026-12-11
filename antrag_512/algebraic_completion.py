"""Observation-only public-key completion and full-key reconstruction.

All transforms here are exact modular arithmetic or the known native FFT.
No clean coefficient vector or clean cache is accepted by the decoder.
"""
import numpy as np

from experiment import LOG_PRIOR
from structured_decoder import structured_score
from channel_models import key_log_likelihood

N, Q, ALPHA = 512, 12289, 1.15


def negacyclic(a, b):
    c = np.convolve(np.asarray(a, dtype=np.int64), np.asarray(b, dtype=np.int64))
    out = c[:N].copy()
    out[:N-1] -= c[N:]
    return out


def center(a):
    return (np.asarray(a, dtype=np.int64) + Q//2) % Q - Q//2


class PublicCompletion:
    """Precompute only functions of a supplied public key h."""
    inverse_matrix = None
    forward_matrix = None

    @classmethod
    def setup(cls):
        if cls.forward_matrix is not None:
            return
        primitive = next(a for a in range(2, Q)
                         if pow(a, (Q-1)//2, Q) != 1 and pow(a, (Q-1)//3, Q) != 1)
        psi = pow(primitive, (Q-1)//(2*N), Q)
        roots = [pow(psi, 2*j+1, Q) for j in range(N)]
        v = np.empty((N, N), dtype=np.int64)
        w = np.empty((N, N), dtype=np.int64)
        ni = pow(N, -1, Q)
        for j, root in enumerate(roots):
            vi, wi, ri = 1, ni, pow(root, -1, Q)
            for k in range(N):
                v[j,k], w[k,j] = vi, wi
                vi, wi = vi*root % Q, wi*ri % Q
        cls.forward_matrix, cls.inverse_matrix = v, w

    def __init__(self, h):
        self.setup()
        self.h = np.asarray(h, dtype=np.int64) % Q
        freq = self.forward_matrix @ self.h % Q
        self.h_inverse = None
        if np.all(freq != 0):
            inv = np.array([pow(int(x), -1, Q) for x in freq], dtype=np.int64)
            self.h_inverse = center(self.inverse_matrix @ inv % Q)
            check = negacyclic(self.h, self.h_inverse) % Q
            assert check[0] == 1 and np.count_nonzero(check[1:]) == 0

    def pairs(self, candidates_f, candidates_g, transform):
        """Complete either side, retain int8, odd-sum, and ring-band candidates."""
        pairs, seen = [], set()
        stats = dict(inputs_f=len(candidates_f), inputs_g=len(candidates_g),
                     h_invertible=self.h_inverse is not None, completed_small=0,
                     rejected_parity=0, rejected_band=0, unique_pairs=0)
        for index, candidates in enumerate((candidates_f, candidates_g)):
            if index == 1 and self.h_inverse is None:
                continue
            for candidate in candidates:
                a = np.asarray(candidate, dtype=np.int64)
                other = center(negacyclic(self.h if index == 0 else self.h_inverse, a))
                if np.any(other < -128) or np.any(other > 127):
                    continue
                stats['completed_small'] += 1
                f,g = (a,other) if index == 0 else (other,a)
                if (int(f.sum()) % 2 == 0) or (int(g.sum()) % 2 == 0):
                    stats['rejected_parity'] += 1
                    continue
                f,g = f.astype(np.int8),g.astype(np.int8)
                key = f.tobytes()+g.tobytes()
                if key in seen:
                    continue
                seen.add(key)
                zf,zg = transform.fft(f),transform.fft(g)
                energy = zf[:N//2]**2+zf[N//2:]**2+zg[:N//2]**2+zg[N//2:]**2
                if np.any(energy < Q/ALPHA**2-1e-8) or np.any(energy > Q*ALPHA**2+1e-8):
                    stats['rejected_band'] += 1
                    continue
                pairs.append((f,g))
        stats['unique_pairs'] = len(pairs)
        return pairs,stats


def unique_candidates(results):
    out,seen = [],set()
    for result in results:
        for a in result['candidates']:
            a = np.asarray(a,dtype=np.int8)
            code = a.tobytes()
            if code not in seen:
                seen.add(code);out.append(a)
    return out


def select_completion(pairs, obs_i, obs_cache, p01,p10, transform, bridge,
                      model='independent', rho=.5, full_cache=False):
    """Reconstruct candidate F,G; score either base observations or all fields."""
    best, best_score = None, -float('inf')
    diagnostic=[]
    for f,g in pairs:
        rebuilt = bridge.reconstruct(f,g)
        if rebuilt is None:
            diagnostic.append({'ntru_succeeded':False});continue
        cf=rebuilt['coefficients']
        det = negacyclic(cf[0],cf[3])-negacyclic(cf[1],cf[2])
        assert det[0] == Q and np.count_nonzero(det[1:]) == 0
        if full_cache:
            score = key_log_likelihood(cf,rebuilt['caches'],obs_i,obs_cache,p01,p10,
                                       model=model,rho=rho,ignore_low_bits=16)
            score += float(LOG_PRIOR[cf[:2].astype(int)+128].sum())
        else:
            score = sum(structured_score(cf[i],obs_i[i],{'base':obs_cache[i]},
                        p01,p10,transform,mode='single',prefix_bits=48) for i in range(2))
        diagnostic.append({'ntru_succeeded':True,'score':score})
        if score > best_score:
            best,best_score=rebuilt,score
    return best,{'candidates':len(pairs),'selected_score':None if best is None else best_score,
                 'scores':diagnostic}
