"""Evaluation only: run after the blind decoder has already committed outputs."""
from pathlib import Path
import json,hashlib
import numpy as np
ROOT=Path(__file__).resolve().parent
result=json.loads((ROOT/'blind_early_results.json').read_text())
labels=json.loads((ROOT/'evaluation_only/case_labels.json').read_text())
summary=[]
for sample in result['samples']:
 tag=sample['case'];truth=np.load(ROOT/f'evaluation_only/case_{tag}.npz')
 ref=truth['coefficients'];out=np.asarray(sample['coefficients'],dtype=np.int8)
 rows=[]
 for step in sample['history']:
  chk=step['verification']
  rows.append({'round':step['round'],'mode_errors_posthoc':[int(np.count_nonzero(np.asarray(s['mode'])!=ref[i])) for i,s in enumerate(step['states'])],
   'candidate_counts':[s['candidate_count'] for s in step['states']],
   'mode_public_nonzero':step['current_mode_public_residual_nonzero'],
   'new_attempts':chk['new_completion_attempts'],'total_attempts':chk['cumulative_completion_attempts'],
   'valid_candidates':chk['valid_candidates'],'decision':chk['decision'],
   'rejection_details':chk['details']})
 rec=np.load(ROOT/f'recovered_{tag}.npz')
 entry={'case':tag,'key_id_posthoc':labels[tag],'stop_round':sample['stop_round'],
        'four_exact_posthoc':bool(np.array_equal(out,ref)),
        'cache_bits_exact_posthoc':bool(np.array_equal(rec['caches'].view(np.uint64),truth['caches'].view(np.uint64))),
        'verified':sample['history'][-1]['verification']['signature_check']['verified'],
        'h_invertible':sample['history'][0]['verification']['h_invertible'],
        'seconds_single_run':sample['seconds'],'rounds':rows}
 summary.append(entry)
print(json.dumps(summary,indent=2))
(ROOT/'evaluation_summary.json').write_text(json.dumps({'evaluation_after_output':True,'not_new_independent_keys':True,'samples':summary},indent=2))
