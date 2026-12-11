"""Reproducible channel checks; does not run or tune a recovery algorithm."""
import json
import math
from pathlib import Path

import numpy as np

from channel_models import (channel_uniforms, byte_log_likelihood,
                            theoretical_flip_correlation, TOTAL_BYTES, OFFSETS)

ROOT = Path(__file__).resolve().parent


def main():
    p01 = .001
    rho = .5
    exact_checks = []
    for p10 in [.01, .05, .1]:
        for model in ['independent', 'cacheline']:
            clean = np.array([2], dtype=np.uint8)  # retained bits are 0,1
            mask = np.array([3], dtype=np.uint8)
            probabilities = []
            for observed in range(4):
                val = math.exp(byte_log_likelihood(clean, np.array([observed],np.uint8),
                                                    p01,p10,model,rho,64,0,mask))
                true = np.array([0,1]); read = np.array([observed&1,(observed>>1)&1])
                flip = true != read; p = np.array([p01,p10])
                independent = np.prod(np.where(flip,p,1-p))
                upper = min(p[flip], default=1.); lower = max(p[~flip], default=0.)
                expected = independent if model == 'independent' else (
                    (1-rho)*independent + rho*max(0.,upper-lower))
                assert abs(val-expected) < 1e-14
                probabilities.append(val)
            assert abs(sum(probabilities)-1.) < 1e-14
            all_masked = byte_log_likelihood(clean,np.array([255],np.uint8),p01,p10,
                                             model,rho,64,0,np.array([0],np.uint8))
            assert abs(all_masked) < 1e-14
            a = np.array([0,0],np.uint8); y = np.array([1,1],np.uint8)
            cross_line = byte_log_likelihood(a,y,p01,p10,model,rho,2,1,np.array([1,1],np.uint8))
            assert abs(cross_line - 2*math.log(p01)) < 1e-12
            exact_checks.append({'p01':p01,'p10':p10,'model':model,
                                  'two_retained_bit_probabilities':probabilities,
                                  'normalization':sum(probabilities),
                                  'all_masked_loglike':all_masked,
                                  'partial_line_boundary_check':True})
    rows = []
    # Select two bit positions from every actual 64-byte simulated line.
    # Lines, and batches, are independent, so first-position counts have their
    # usual binomial standard error; within-line flips need not be independent.
    for model in ['independent', 'cacheline']:
        pairs = []
        for batch in range(64):
            u = channel_uniforms(4096*64, [72612007,batch], model, rho,64,0)
            pairs.append(u.reshape(4096,512)[:,:2].copy())
        pairs = np.concatenate(pairs)
        assert pairs.shape == (262144,2)
        for pa,pb in [(p01,p01),(.01,.01),(.05,.05),(.1,.1),
                      (p01,.01),(p01,.05),(p01,.1)]:
            a = pairs[:,0] < pa; b = pairs[:,1] < pb
            rate_a = a.mean();rate_b = b.mean()
            z_a = (rate_a-pa)/math.sqrt(pa*(1-pa)/len(a))
            z_b = (rate_b-pb)/math.sqrt(pb*(1-pb)/len(b))
            assert abs(z_a)<6 and abs(z_b)<6
            measured = float(np.corrcoef(a,b)[0,1])
            predicted = theoretical_flip_correlation(pa,pb, rho if model=='cacheline' else 0.)
            assert abs(measured-predicted)<.15
            rows.append({'model':model,'independent_lines':len(a),'p_a':pa,'p_b':pb,
                         'observed_a':rate_a,'observed_b':rate_b,
                         'marginal_z_a':z_a,'marginal_z_b':z_b,
                         'predicted_flip_correlation':predicted,
                         'observed_flip_correlation':measured})
    result = {'exact_masked_likelihood_checks':exact_checks,
              'marginal_and_correlation_checks':rows,
              'layout_bytes':TOTAL_BYTES,'field_offsets':OFFSETS,
              'all_checks_passed':True,
              'note':'Validation data are independent channel simulations, not decoder inputs.'}
    (ROOT/'channel_validation.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
