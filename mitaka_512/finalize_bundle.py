"""Validate the complete batch, create named CSV and a reproducibility archive."""
from pathlib import Path
import hashlib
import json
import shutil
import zipfile
import numpy as np

ROOT=Path(__file__).resolve().parent
evaluation=json.loads((ROOT/'evaluation.json').read_text())
catalog=json.loads((ROOT/'catalog.json').read_text())
audit=json.loads((ROOT/'input_audit.json').read_text())
assert len(catalog)==len(evaluation['rows'])==300
assert len({x['case'] for x in catalog})==300
assert len({x['evaluation_key'] for x in catalog})==100
assert len({x['fg_sha256'] for x in audit['keys']})==100
assert all(x['C_source_compiled_and_arrays_checked'] and x['original_signature_flags']==7 for x in audit['keys'])
assert all(x['completed']==x['distinct_keys']==100 for x in evaluation['summary'])
assert sorted(x['p10'] for x in evaluation['summary'])==[.01,.05,.1]
for entry in catalog:
    case=entry['case']
    result=json.loads((ROOT/'results'/f'{case}.json').read_text())
    assert result['reference_access_denied'] and result['completion_backend']=='authors Sage computeFG'
    assert result['round']<=20
    with np.load(ROOT/'inputs'/f'{case}.npz',allow_pickle=False) as z:
        assert set(z.files)=={'integer_storage','expanded_storage','public_h'}
        assert z['integer_storage'].dtype==np.uint8 and z['integer_storage'].size==16384
        assert z['expanded_storage'].dtype==np.uint8 and z['expanded_storage'].size==57344
    assert (ROOT/'results'/f'{case}_candidates.npz').exists()
    if result['status']=='accepted':assert (ROOT/'results'/f'{case}_recovered.npz').exists()
for rec in json.loads((ROOT/'frozen_inference.json').read_text()):
    assert hashlib.sha256((ROOT/rec['file']).read_bytes()).hexdigest()==rec['sha256']
assert json.loads((ROOT/'seed_reproduction_check.json').read_text())['passed']
report=ROOT.parent/'Mitaka512_Sage100_results_v1.md'
assert report.exists() and '\\text{' in report.read_text()
assert not any(ord(ch)<32 and ch not in '\n\r\t' for ch in report.read_text())
csvfile=ROOT.parent/'Mitaka512_Sage100_per_case_v1.csv'
shutil.copyfile(ROOT/'per_case_results.csv',csvfile)
check=dict(distinct_valid_sage_keys=100,compiled_C_key_files=100,noise_cases=300,
           exact_scoring_after_recovery=True,frozen_inference_hashes_verified=True,
           independent_seed_reproduction_passed=True,all_outputs_recorded=True)
(ROOT/'artifact_validation.json').write_text(json.dumps(check,indent=2))
excluded_dirs={'runtime','build','__pycache__'}
excluded_files={'manifest_sha256.json','progress_evaluation_summary.json','pilot_evaluation_summary.json',
                'final_artifact_validation.json'}
files=[p for p in sorted(ROOT.rglob('*')) if p.is_file()
       and not (set(p.relative_to(ROOT).parts)&excluded_dirs)
       and p.name not in excluded_files and not p.name.endswith(('.pyc','.tmp'))]
manifest={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
manifestfile=ROOT/'manifest_sha256.json';manifestfile.write_text(json.dumps(manifest,indent=2))
files.append(manifestfile)
archive=ROOT.parent/'Mitaka512_Sage100_three_rates_v1_repro.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
    for p in files:z.write(p,'mitaka_sage100_v1/'+str(p.relative_to(ROOT)))
with zipfile.ZipFile(archive) as z:assert z.testzip() is None
print(json.dumps(dict(validation=check,files=len(files),archive_bytes=archive.stat().st_size,
                      report_bytes=report.stat().st_size,csv_bytes=csvfile.stat().st_size),indent=2))
