"""Sage completion service: accepts only recovered f,g candidates over stdin."""
from pathlib import Path
import json
import sys
import time
import keygen_batch

ROOT=Path(__file__).resolve().parent
def guard(event,args):
    if event=='open' and args and isinstance(args[0],(str,bytes)):
        p=str(Path(args[0]).resolve())
        if any('/'+x+'/' in p for x in ['generation','evaluation_only','c_keys']):
            raise RuntimeError('Completion service cannot read reference keys')
sys.addaudithook(guard)
keygen_batch.initialize()
ns=keygen_batch.NS
K=ns['K'];q=12289;n=512
R=ns['PolynomialRing'](ns['GF'](q),'X');modulus=R.gen()**n+1
print(json.dumps({'ready':True}),flush=True)
for line in sys.stdin:
    start=time.monotonic()
    try:
        request=json.loads(line)
        f,g=K(request['f']),K(request['g'])
        F,G=ns['computeFG'](f,g)
        arrays=[a.list()+[0]*(n-len(a.list())) for a in [f,g,F,G]]
        if any(ns['QQ'](x).denominator()!=1 for a in arrays for x in a):
            result={'ok':False,'reason':'nonintegral_basis'}
        else:
            c=[[int(x) for x in a] for a in arrays]
            hp=(R(c[1])*R(c[0]).inverse_mod(modulus))%modulus
            h=[int(x) for x in hp.list()]+[0]*(n-len(hp.list()))
            assert f*G-g*F==q
            result={'ok':True,'coefficients':c,'public_h':h,'exact_ntru':True}
    except Exception as e:
        result={'ok':False,'reason':type(e).__name__,'message':str(e)}
    result['seconds']=time.monotonic()-start
    print(json.dumps(result,separators=(',',':')),flush=True)
