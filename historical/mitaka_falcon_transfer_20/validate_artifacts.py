"""Validate recorded experiment boundaries and exact-recovery results."""
from pathlib import Path
import ast, json, hashlib, platform, subprocess
import numpy as np
import scipy
import threadpoolctl
ROOT=Path(__file__).resolve().parent
def validate():
    original=ast.parse((ROOT/'provenance/antrag_iterative_reference.py').read_text())
    current=ast.parse((ROOT/'core/moments.py').read_text())
    funcs=lambda t:{n.name:ast.dump(n,include_attributes=False) for n in t.body if isinstance(n,ast.FunctionDef)}
    a,b=funcs(original),funcs(current)
    names=['_integer_moments','_fourier_moments','_extrinsic']
    assert all(a[n]==b[n] for n in names)
    assert (ROOT/'provenance/antrag_float_posterior_reference.py').read_bytes()==(ROOT/'core/float_posterior.py').read_bytes()
    catalog=json.loads((ROOT/'catalog.json').read_text())
    assert len(catalog)==240
    for row in catalog:
        with np.load(ROOT/'inputs'/f"{row['case']}.npz") as z:
            expected={'expanded_storage','public_h'}
            if row['mode']=='integer_fft':expected.add('integer_storage')
            assert set(z.files)==expected
            assert z['expanded_storage'].dtype==np.uint8
            assert z['public_h'].shape==(512,)
    counts=dict(trials=0,accepted=0,flags7=0,initially_accepted=0)
    for folder,total in [('results',240),('results_copies',120)]:
        evaluation=json.loads((ROOT/f'{folder}_evaluation.json').read_text())
        assert len(evaluation['rows'])==total
        assert all(s['completed']==20 and s['false_accept']==0 for s in evaluation['summary'])
        for e in evaluation['rows']:
            r=json.loads((ROOT/folder/f"{e['case']}.json").read_text())
            counts['trials']+=1
            counts['initially_accepted']+=int(r['trace'][0]['verification']['decision']=='accept')
            assert 'mode_errors_by_round' not in r
            if e['status']=='accepted':
                assert e['functional_verified'] and e['exact_fg'] and e['exact_four'] and e['exact_expanded']
                counts['accepted']+=1
                flags=r['trace'][-1]['verification']['signature_flags']
                assert flags==7
                counts['flags7']+=1
    assert counts==dict(trials=360,accepted=210,flags7=210,initially_accepted=0)
    report=(ROOT/'Mitaka_Falcon_storage_transfer_v1.md').read_text()
    assert '__RESULT_TABLE__' not in report and '__COUNTS__' not in report and '__TIME_TABLE__' not in report
    data=dict(checks_passed=True,core_function_AST_identical=names,float_module_identical=True,
              observation_field_whitelist_passed=240,counts=counts)
    (ROOT/'artifact_validation.json').write_text(json.dumps(data,indent=2))
    environment=dict(python=platform.python_version(),platform=platform.platform(),machine=platform.machine(),
                     numpy=np.__version__,scipy=scipy.__version__,threadpoolctl=threadpoolctl.__version__,
                     cc=subprocess.check_output(['cc','--version'],text=True).splitlines()[0])
    (ROOT/'machine_environment.json').write_text(json.dumps(environment,indent=2))
    print(json.dumps(data))
if __name__=='__main__':validate()

