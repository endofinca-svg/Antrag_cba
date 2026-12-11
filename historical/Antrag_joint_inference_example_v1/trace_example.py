"""Observe the existing decoder without changing updates or selecting via truth."""
from pathlib import Path
import sys,json,hashlib,inspect
import numpy as np
from scipy.special import logsumexp
from threadpoolctl import threadpool_limits
ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'decoder'
INPUT=ROOT/'noisy_example.npz'
sys.path.insert(0,str(SOURCE))
from experiment import Transform,VALUES,integer_posterior
import iterative
threadpool_limits(limits=1)
T=Transform()
with np.load(INPUT) as z:
    oi=z['integers'].copy();oz=z['fft_words'].copy();h=z['public_h'].copy()
# Only noisy inputs and public parameters are loaded before all recovery outputs.
source_lines,first=inspect.getsourcelines(iterative.recover_iterative)
line_float=next(first+i for i,s in enumerate(source_lines) if s.lstrip().startswith('proposed_yx ='))
line_integer=next(first+i for i,s in enumerate(source_lines) if s.lstrip().startswith('rounded ='))
records=[];arrays={};decoded=[]
for poly in [0,1]:
    steps={}
    def trace(frame,event,arg):
        if frame.f_code is not iterative.recover_iterative.__code__:return None
        if event=='line':
            loc=frame.f_locals
            if frame.f_lineno==line_float:
                k=int(loc['iteration'])
                steps.setdefault(k,{})['float']={n:np.asarray(loc[n]).copy() for n in ['precision_xy','natural_xy','z_mean','z_variance']}
            elif frame.f_lineno==line_integer:
                k=int(loc['iteration'])
                steps.setdefault(k,{})['integer']={n:np.asarray(loc[n]).copy() for n in ['precision_yx','natural_yx','x_mean','x_variance','x_mode']}
        return trace
    sys.settrace(trace)
    result=iterative.recover_iterative(oi[poly],oz[poly],.001,.1,T,max_iter=20,top_bits=6)
    sys.settrace(None)
    ll,mean,var,mode=integer_posterior(oi[poly],.001,.1)
    decoded.append(result)
    arrays[f'p{poly}_initial_logp']=ll-logsumexp(ll,axis=1)[:,None]
    arrays[f'p{poly}_initial_mean']=mean
    arrays[f'p{poly}_initial_var']=var
    arrays[f'p{poly}_initial_mode']=mode
    for k,st in steps.items():
        for stage,xs in st.items():
            for n,v in xs.items():arrays[f'p{poly}_t{k+1}_{n}']=v
        if 'integer' in st:
            v=st['integer'];logp=ll+v['natural_yx'][:,None]*VALUES[None,:]-.5*v['precision_yx']*VALUES[None,:]**2
            arrays[f'p{poly}_t{k+1}_logp']=logp-logsumexp(logp,axis=1)[:,None]
    records.append({'poly':poly,'history':result['history'],'scores':result['scores'],'candidate_count':len(result['candidates']),'selected_index':int(np.argmax(result['scores'])),'candidate_hash':hashlib.sha256(np.asarray(result['candidate'],dtype=np.int8).tobytes()).hexdigest()})
    print(json.dumps({'poly':poly,'iterations':len(result['history']),'candidates':len(result['candidates'])}),flush=True)
np.savez_compressed(ROOT/'iteration_trace.npz',**arrays)
np.savez_compressed(ROOT/'noisy_example.npz',integers=oi,fft_words=oz,public_h=h)
# Decoder outputs are now fixed. Truth is opened only for explanatory statistics.
with np.load(ROOT/'evaluation_only/reference.npz') as d:
    truth=d['truth'].copy();clean=d['clean_fft'].copy()
with np.load(ROOT/'evaluation_only/expected_output.npz') as d:
    old=d['selected'].copy()
for p,r in enumerate(records):
    result=decoded[p]
    assert np.array_equal(np.asarray(old[p]),result['candidate'])
    r['raw_errors_posthoc']=int(np.count_nonzero(oi[p]!=truth[p]))
    r['integer_map_errors_posthoc']=int(np.count_nonzero(result['integer_map']!=truth[p]))
    r['selected_errors_posthoc']=int(np.count_nonzero(result['candidate']!=truth[p]))
    r['candidate_errors_posthoc']=[int(np.count_nonzero(c!=truth[p])) for c in result['candidates']]
    r['iteration_errors_posthoc']=[]
    for k in range(1,len(r['history'])+1):
        if f'p{p}_t{k}_x_mode' not in arrays:continue
        r['iteration_errors_posthoc'].append({'iteration':k,'mode_errors':int(np.count_nonzero(arrays[f'p{p}_t{k}_x_mode']!=truth[p])),'round_mean_errors':int(np.count_nonzero(np.clip(np.rint(arrays[f'p{p}_t{k}_x_mean']),-128,127)!=truth[p]))})
    print(json.dumps(r,ensure_ascii=False),flush=True)
    candidates=np.flatnonzero(arrays[f'p{p}_initial_mode']!=truth[p])
    details=[]
    for i in candidates:
        row={'index':int(i),'truth_posthoc':int(truth[p,i]),'observed':int(oi[p,i]),'initial_mode':int(arrays[f'p{p}_initial_mode'][i]),'initial_p_true':float(np.exp(arrays[f'p{p}_initial_logp'][i,int(truth[p,i])+128])),'updates':[]}
        for k in range(1,len(r['history'])+1):
            if f'p{p}_t{k}_logp' not in arrays:continue
            row['updates'].append({'iteration':k,'mode':int(arrays[f'p{p}_t{k}_x_mode'][i]),'p_true':float(np.exp(arrays[f'p{p}_t{k}_logp'][i,int(truth[p,i])+128])),'message_mean':float(arrays[f'p{p}_t{k}_natural_yx'][i]/arrays[f'p{p}_t{k}_precision_yx']),'message_var':float(1/arrays[f'p{p}_t{k}_precision_yx'])})
        details.append(row)
    r['initially_wrong_positions_posthoc']=details
summary={'date':'2026-12-07','key_id_posthoc':66,'p01':.001,'p10':.1,'scenario':'native_iid','n':512,'q':12289,'decoder_unchanged':True,'outputs_match_previous':True,'truth_used_for_decoding':False,'source_sha256':{n:hashlib.sha256((SOURCE/n).read_bytes()).hexdigest() for n in ['iterative.py','experiment.py','float_posterior.py']},'polynomials':records}
(ROOT/'example_trace.json').write_text(json.dumps(summary,indent=2))
np.savez_compressed(ROOT/'posthoc_reference.npz',truth=truth,clean_fft=clean)
for p,r in enumerate(records):
    ranked=sorted(r['initially_wrong_positions_posthoc'],key=lambda x:x['initial_p_true'])
    print('SELECTED_COORDINATES',p,json.dumps(ranked[:6],ensure_ascii=False))
