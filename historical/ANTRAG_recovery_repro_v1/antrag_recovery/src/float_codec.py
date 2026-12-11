"""Bounded candidate decoder for actual duplicated ANT-RAG FFT cache plus beta2.

This is a heuristic maximum-score decoder, not a certified exact-hint extractor.
Search cells indexed by the upper 32 IEEE754 bits (20 explicit mantissa bits).
Low 32 bits are marginalized approximately by maximizing over compatible beta
cells; floating implementation tolerance is small relative to these cells.
"""
import numpy as np
from numba import njit, prange

@njit(cache=True)
def pop32(v):
    v=np.uint32(v)
    v=v-((v>>1)&np.uint32(0x55555555))
    v=(v&np.uint32(0x33333333))+((v>>2)&np.uint32(0x33333333))
    v=(v+(v>>4))&np.uint32(0x0f0f0f0f)
    return int(((v*np.uint32(0x01010101))>>24)&255)

@njit(cache=True)
def logchan(x,obs,logs):
    n1=pop32(x);n10=pop32(x & ~obs);n01=pop32(~x & obs)
    return n10*logs[0]+(n1-n10)*logs[1]+n01*logs[2]+(32-n1-n01)*logs[3]

@njit(cache=True)
def cell_value(hi,lo):
    return np.uint64(np.uint64(hi)<<np.uint64(32)|np.uint64(lo)).view(np.float64)

@njit(cache=True)
def high_word(x):
    return np.uint32(np.float64(x).view(np.uint64)>>np.uint64(32))

@njit(cache=True)
def score_cell(hi,a,b,c,scale,bound,logs):
    x=cell_value(hi,np.uint64(0x80000000))
    if not np.isfinite(x) or abs(x)>bound:
        return -1e300
    left=cell_value(hi,np.uint64(0))/scale
    right=cell_value(hi,np.uint64(0xffffffff))/scale
    c0=high_word(left);c1=high_word(right)
    lo=min(c0,c1);up=max(c0,c1)
    if up-lo>4:return -1e300
    beta_score=-1e300
    for k in range(int(lo),int(up)+1):
        beta_score=max(beta_score,logchan(np.uint32(k),c,logs))
    # Fixed weak smooth prior; no training or test truth used in candidate ranking.
    prior=-.5*x*x/(bound*bound/4)
    return logchan(hi,a,logs)+logchan(hi,b,logs)+beta_score+prior

@njit(cache=True,parallel=True)
def decode_upper32(a,b,c,scale,bound,logs,max_flips):
    n=len(a);out=np.empty(n);gap=np.empty(n);bits=np.empty(n,dtype=np.uint32)
    for i in prange(n):
        base=a[i]|b[i]
        best=-1e300;second=-1e300;bestcell=base
        score=score_cell(base,a[i],b[i],c[i],scale,bound,logs)
        best=score
        for p in range(32):
            cell=base^(np.uint32(1)<<np.uint32(p))
            score=score_cell(cell,a[i],b[i],c[i],scale,bound,logs)
            if score>best:second=best;best=score;bestcell=cell
            elif score>second:second=score
            if max_flips>=2:
                for r in range(p):
                    cell=base^(np.uint32(1)<<np.uint32(p))^(np.uint32(1)<<np.uint32(r))
                    score=score_cell(cell,a[i],b[i],c[i],scale,bound,logs)
                    if score>best:second=best;best=score;bestcell=cell
                    elif score>second:second=score
        out[i]=cell_value(bestcell,np.uint64(0x80000000));gap[i]=best-second;bits[i]=bestcell
    return out,gap,bits

def decode_fft_scalar(a,b,c,q,alpha,p10,p01,sign=1,max_flips=2):
    shape=a.shape
    aa=np.ascontiguousarray(a).view(np.uint64).reshape(-1)
    bb=np.ascontiguousarray(b).view(np.uint64).reshape(-1)
    cc=np.ascontiguousarray(c).view(np.uint64).reshape(-1)
    logs=np.log(np.array([p10,1-p10,p01,1-p01]))
    vals,gaps,bits=decode_upper32((aa>>32).astype(np.uint32),(bb>>32).astype(np.uint32),
        (cc>>32).astype(np.uint32),sign*q,alpha*np.sqrt(q),logs,max_flips)
    return vals.reshape(shape),gaps.reshape(shape),bits.reshape(shape)

@njit(cache=True)
def insert_candidate(values,scores,hi,score):
    val=cell_value(hi,np.uint64(0x80000000));K=len(values)
    position=K-1
    for j in range(K):
        if scores[j]>-1e299 and abs(val-values[j])<.001:
            if score<=scores[j]:return
            position=j;break
    if score<=scores[position]:return
    values[position]=val;scores[position]=score
    while position>0 and scores[position]>scores[position-1]:
        values[position],values[position-1]=values[position-1],values[position]
        scores[position],scores[position-1]=scores[position-1],scores[position]
        position-=1

@njit(cache=True,parallel=True)
def candidate_upper32(a,b,c,scale,bound,logs,K):
    n=len(a);vals=np.zeros((n,K));scores=np.full((n,K),-1e300)
    for i in prange(n):
        base=a[i]|b[i]
        score=score_cell(base,a[i],b[i],c[i],scale,bound,logs)
        insert_candidate(vals[i],scores[i],base,score)
        for p in range(32):
            cell=base^(np.uint32(1)<<np.uint32(p))
            score=score_cell(cell,a[i],b[i],c[i],scale,bound,logs)
            insert_candidate(vals[i],scores[i],cell,score)
            for r in range(p):
                cell=base^(np.uint32(1)<<np.uint32(p))^(np.uint32(1)<<np.uint32(r))
                score=score_cell(cell,a[i],b[i],c[i],scale,bound,logs)
                insert_candidate(vals[i],scores[i],cell,score)
    return vals,scores

def decode_fft_candidates(a,b,c,q,alpha,p10,p01,sign=1,K=12):
    shape=a.shape
    aa=np.ascontiguousarray(a).view(np.uint64).reshape(-1)
    bb=np.ascontiguousarray(b).view(np.uint64).reshape(-1)
    cc=np.ascontiguousarray(c).view(np.uint64).reshape(-1)
    vals,scores=candidate_upper32((aa>>32).astype(np.uint32),(bb>>32).astype(np.uint32),
      (cc>>32).astype(np.uint32),sign*q,alpha*np.sqrt(q),np.log(np.array([p10,1-p10,p01,1-p01])),K)
    return vals.reshape(shape+(K,)),scores.reshape(shape+(K,))

@njit(cache=True)
def coefficient_cost(y,byte_cost,weight):
    cost=0.
    for i in range(len(y)):
        rounded=int(np.rint(y[i]))
        if rounded < -128 or rounded>127:return 1e200
        cost+=byte_cost[i,rounded+128]+weight*(y[i]-rounded)**2
    return cost

@njit(cache=True)
def refine_candidates(values,scores,inverse_rows,byte_cost,weight=20.,passes=3):
    """Coordinate descent on integrality + byte likelihood + spectral score.

    Candidate cells remain hypotheses; no intermediate value is certified exact.
    """
    n,K=values.shape
    choice=np.zeros(n,dtype=np.int64)
    y=values[:,0]@inverse_rows
    order=np.argsort(scores[:,0]-scores[:,1])
    accepted=0
    for iteration in range(passes):
        changed=0
        for pos in order:
            old=choice[pos];best=old;current=coefficient_cost(y,byte_cost,weight)
            best_cost=current
            for alt in range(K):
                if alt==old or scores[pos,alt]<-1e299:continue
                delta=values[pos,alt]-values[pos,old]
                proposal=y+delta*inverse_rows[pos]
                score=coefficient_cost(proposal,byte_cost,weight)+scores[pos,old]-scores[pos,alt]
                if score<best_cost-1e-9:best_cost=score;best=alt
            if best!=old:
                y+=(values[pos,best]-values[pos,old])*inverse_rows[pos]
                choice[pos]=best;changed+=1;accepted+=1
        if changed==0:break
    return y,choice,accepted
