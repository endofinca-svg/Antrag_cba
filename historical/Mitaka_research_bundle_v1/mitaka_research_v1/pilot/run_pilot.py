#!/usr/bin/env python3
"""Reproducible local-prefix experiment; not a complete Mitaka key recovery."""
import argparse, json, math, re, hashlib
from pathlib import Path
import numpy as np

SEED=20261202
ROOT=Path(__file__).resolve().parent
Q=12289
BND=math.sqrt(89985.416/1.7424)  # sampler feasibility, public n=512 parameters
PREFIX=20  # binary64 sign, 11 exponent, 8 most significant fraction bits
SHIFT=64-PREFIX
MASKS=np.array([0]+[1<<i for i in range(PREFIX)]+[(1<<i)|(1<<j) for i in range(PREFIX) for j in range(i)],dtype=np.uint64)

def channel_words(words,p10,p01,rng):
    z=words.copy()
    for k in range(64):
        ones=((words>>np.uint64(k))&1).astype(bool)
        flip=rng.random(words.size)<np.where(ones,p10,p01)
        z ^= flip.astype(np.uint64)<<np.uint64(k)
    return z

def prefix_cost(cand,observed,p10,p01):
    costs=np.zeros(len(cand))
    for k in range(PREFIX):
        b=(cand>>np.uint64(k))&1
        ob=(int(observed)>>k)&1
        prob=np.where(b==1,(1-p10) if ob else p10,p01 if ob else (1-p01))
        costs-=np.log(prob)
    return costs

def interval(prefix):
    lo_bits=prefix<<np.uint64(SHIFT)
    hi_bits=lo_bits | np.uint64((1<<SHIFT)-1)
    a=lo_bits.view(np.float64); b=hi_bits.view(np.float64)
    return np.minimum(a,b),np.maximum(a,b)

def generated_scaled_prefixes(xp,xl,xh,sign):
    """Outward-padded image intervals; retain IEEE sign, including signed zero.

    On each x-prefix interval the sign is fixed. Work on nonnegative
    magnitudes, divide by positive q, pad one adjacent representable value
    outwards, and enumerate every intersecting 20-bit magnitude prefix.
    This handles subnormals/underflow without traversing signed raw-bit order.
    """
    maglo=np.minimum(abs(xl),abs(xh))
    maghi=np.maximum(abs(xl),abs(xh))
    ylo=np.maximum(0.,np.nextafter(maglo/Q,-np.inf))
    yhi=np.nextafter(maghi/Q,np.inf)
    first=ylo.view(np.uint64)>>np.uint64(SHIFT)
    last=yhi.view(np.uint64)>>np.uint64(SHIFT)
    count=(last-first+1).astype(np.int64)
    # Safety diagnostic, not truncation: fail visibly if unexpected interval width.
    assert np.all((count>=1)&(count<=8)), ('unexpected image-prefix span',count)
    rows=np.repeat(np.arange(len(xp)),count)
    starts=np.repeat(np.cumsum(count)-count,count)
    offsets=np.arange(len(rows))-starts
    magprefix=first[rows]+offsets.astype(np.uint64)
    signprefix=((xp[rows]>>np.uint64(PREFIX-1)) ^ np.uint64(sign<0))<<np.uint64(PREFIX-1)
    yp=magprefix|signprefix
    return rows,yp,count

def pair_prefix_pilot(vals,signs,rng):
    # f and g have direct exact GSO duplicates and signed-scaled beta2 entries.
    # Actual signs: beta21=f/q and beta20=-g/q. Noise is applied before any relation transform.
    bits=vals.view(np.uint64)
    scaled=(signs*vals/Q).view(np.uint64)
    cleanprefix=bits>>np.uint64(SHIFT)
    cleanbeta=scaled>>np.uint64(SHIFT)
    configs=[(0.03,0.001),(0.10,0.001),(0.10,0.01)]
    summaries=[]
    for p10,p01 in configs:
        stats={"p10":p10,"p01":p01,"samples":0,"direct_prefix_correct":0,"duplicate_map_prefix_correct":0,"duplicate_constrained_prefix_correct":0,"duplicate_true_prefix_in_support":0,"joint_prefix_correct":0,"joint_no_candidate":0,"true_prefix_in_joint_support":0,"true_pair_in_support":0,"candidate_count_before":0,"candidate_count_after":0,"joint_map_score_has_true_prefix":0,"ties":0,"joint_interval_generated_correct":0,"joint_interval_generated_true_prefix_support":0,"joint_interval_generated_true_pair_support":0,"joint_interval_generated_best_contains_true":0,"joint_interval_generated_ties":0,"interval_generated_pair_count":0,"interval_generated_max_y_per_x":0}
        for rep in range(5):
            a=channel_words(bits,p10,p01,rng)>>np.uint64(SHIFT)
            b=channel_words(bits,p10,p01,rng)>>np.uint64(SHIFT)
            c=channel_words(scaled,p10,p01,rng)>>np.uint64(SHIFT)
            for i in range(len(vals)):
                # Equal prior over prefix bits; independent two-address bit decay.
                # Since p10>p01, MAP disagreement resolves to original bit 1.
                dup=a[i]|b[i]
                xp=np.unique(np.concatenate([a[i]^MASKS,b[i]^MASKS]))
                yp=c[i]^MASKS
                xl,xh=interval(xp); yl,yh=interval(yp)
                # Public spectrum bound: |fhat|,|ghat| <= alpha sqrt(q).
                # Bound from sampler feasibility D <= sigma^2/r^2, public constants.
                validx=np.isfinite(xl)&np.isfinite(xh)&(xh>=-BND)&(xl<=BND)
                validy=np.isfinite(yl)&np.isfinite(yh)&(yh>=-BND/Q)&(yl<=BND/Q)
                xp=xp[validx]; xl=np.maximum(xl[validx],-BND); xh=np.minimum(xh[validx],BND)
                yp=yp[validy]; yl=np.maximum(yl[validy],-BND/Q); yh=np.minimum(yh[validy],BND/Q)
                # Small numerical allowance reflects arithmetic rounding of x/q.
                eps=8*np.finfo(float).eps*np.maximum(1,np.maximum(abs(xl),abs(xh)))
                scaled_lo=np.minimum(signs[i]*Q*yl,signs[i]*Q*yh)
                scaled_hi=np.maximum(signs[i]*Q*yl,signs[i]*Q*yh)
                overlap=(xl[:,None]-eps[:,None]<=scaled_hi[None,:])&(xh[:,None]+eps[:,None]>=scaled_lo[None,:])
                cx=prefix_cost(xp,a[i],p10,p01)+prefix_cost(xp,b[i],p10,p01)
                cy=prefix_cost(yp,c[i],p10,p01)
                dup_tied=np.flatnonzero(abs(cx-cx.min())<1e-10) if len(cx) else []
                dup_constrained=xp[dup_tied[0]] if len(dup_tied) else None
                stats["duplicate_constrained_prefix_correct"]+=int(dup_constrained==cleanprefix[i])
                stats["duplicate_true_prefix_in_support"]+=int(np.any(xp==cleanprefix[i]))
                # Extra method: generate ALL scaled-prefix possibilities from
                # each x interval, instead of restricting y around its observation.
                rows,generated_y,generated_count=generated_scaled_prefixes(xp,xl,xh,signs[i])
                generated_y_cost=prefix_cost(generated_y,c[i],p10,p01)
                profile=np.full(len(xp),np.inf)
                np.minimum.at(profile,rows,generated_y_cost)
                generated_score=cx+profile
                generated_tied=np.flatnonzero(abs(generated_score-generated_score.min())<1e-10)
                generated_pick=generated_tied[0]
                stats["joint_interval_generated_correct"]+=int(xp[generated_pick]==cleanprefix[i])
                stats["joint_interval_generated_best_contains_true"]+=int(np.any(xp[generated_tied]==cleanprefix[i]))
                stats["joint_interval_generated_ties"]+=int(len(generated_tied)>1)
                stats["joint_interval_generated_true_prefix_support"]+=int(np.any(xp==cleanprefix[i]))
                stats["joint_interval_generated_true_pair_support"]+=int(np.any((xp[rows]==cleanprefix[i])&(generated_y==cleanbeta[i])))
                stats["interval_generated_pair_count"]+=len(rows)
                stats["interval_generated_max_y_per_x"]=max(stats["interval_generated_max_y_per_x"],int(generated_count.max()))
                if overlap.size:
                    joint=cx+np.min(np.where(overlap,cy[None,:],np.inf),axis=1)
                    good=np.isfinite(joint)
                else:
                    joint=np.full(len(xp),np.inf);good=np.zeros(len(xp),bool)
                stats['samples']+=1
                stats['direct_prefix_correct']+=int(a[i]==cleanprefix[i])
                stats['duplicate_map_prefix_correct']+=int(dup==cleanprefix[i])
                stats['candidate_count_before']+=len(xp)
                stats['candidate_count_after']+=int(good.sum())
                truex=(xp==cleanprefix[i]);truey=(yp==cleanbeta[i])
                stats['true_prefix_in_joint_support']+=int(np.any(truex&good))
                stats['true_pair_in_support']+=int(np.any(overlap[truex,:][:,truey]))
                if not good.any():
                    stats['joint_no_candidate']+=1
                    continue
                best=np.min(joint)
                tied=np.flatnonzero(abs(joint-best)<1e-10)
                # Deterministic tie rule; also report success allowing every minimizer.
                pick=tied[0]
                stats['ties']+=int(len(tied)>1)
                stats['joint_prefix_correct']+=int(xp[pick]==cleanprefix[i])
                stats['joint_map_score_has_true_prefix']+=int(np.any(truex[tied]))
        for k in ['direct_prefix_correct','duplicate_map_prefix_correct','duplicate_constrained_prefix_correct','duplicate_true_prefix_in_support','joint_prefix_correct','true_prefix_in_joint_support','true_pair_in_support','joint_map_score_has_true_prefix','joint_interval_generated_correct','joint_interval_generated_true_prefix_support','joint_interval_generated_true_pair_support','joint_interval_generated_best_contains_true']:
            stats[k+'_rate']=stats[k]/stats['samples']
        stats['mean_candidates_before']=stats['candidate_count_before']/stats['samples']
        stats['mean_candidates_after']=stats['candidate_count_after']/stats['samples']
        stats['mean_interval_generated_pairs']=stats['interval_generated_pair_count']/stats['samples']
        stats['mean_y_prefixes_per_x']=stats['interval_generated_pair_count']/stats['candidate_count_before']
        summaries.append(stats)
    return summaries

def check_generated_interval_edges():
    """Independent forward check over boundary and random float words."""
    rng=np.random.default_rng(SEED+1)
    base=[0,1,255,256,257,(1022<<8)|255,1023<<8,(1030<<8)|197]
    rand=(rng.integers(0,1031,2000,dtype=np.uint64)<<np.uint64(8))|rng.integers(0,256,2000,dtype=np.uint64)
    positive=np.unique(np.concatenate([np.array(base,dtype=np.uint64),rand]))
    xp=np.concatenate([positive,positive|np.uint64(1<<(PREFIX-1))])
    xl,xh=interval(xp)
    keep=(xh>=-BND)&(xl<=BND)
    xp=xp[keep];xl=np.maximum(xl[keep],-BND);xh=np.minimum(xh[keep],BND)
    tested=0;maxspan=0
    for sign in [-1.,1.]:
        rows,ys,counts=generated_scaled_prefixes(xp,xl,xh,sign)
        maxspan=max(maxspan,int(counts.max()))
        support=[set() for _ in xp]
        for row,y in zip(rows,ys):support[int(row)].add(int(y))
        for tail in [np.zeros(len(xp),dtype=np.uint64),np.full(len(xp),(1<<SHIFT)-1,dtype=np.uint64),rng.integers(0,1<<SHIFT,len(xp),dtype=np.uint64)]:
            word=(xp<<np.uint64(SHIFT))|tail
            values=word.view(np.float64)
            valid=abs(values)<=BND
            target=(sign*values/Q).view(np.uint64)>>np.uint64(SHIFT)
            for row in np.flatnonzero(valid):
                assert int(target[row]) in support[int(row)]
                tested+=1
    return {"forward_samples":tested,"prefix_intervals":len(xp),"signs":[-1,1],"max_y_prefixes_per_x":maxspan,"all_forward_images_in_support":True,"coverage":"random finite prefixes plus signed zero, subnormal and exponent boundary cases; not a proof for every binary64 input"}

def negacyclic_matrix(h):
    n=len(h)
    return np.array([[int(h[(i-j)%n])*(1 if i>=j else -1) for j in range(n)] for i in range(n)],dtype=np.int64)

def solve_mod(A,b,q):
    a=np.column_stack([A,b]).astype(np.int64)%q
    m,n=A.shape; rank=0;piv=[]
    for j in range(n):
        rows=np.flatnonzero(a[rank:,j])
        if not len(rows):continue
        k=rank+int(rows[0]);a[[rank,k]]=a[[k,rank]]
        a[rank]=a[rank]*pow(int(a[rank,j]),-1,q)%q
        for r in range(m):
            if r!=rank:a[r]=(a[r]-a[r,j]*a[rank])%q
        piv.append(j);rank+=1
        if rank==m:break
    ok=not np.any(np.all(a[:,:n]==0,axis=1)&(a[:,n]!=0))
    x=np.zeros(n,dtype=np.int64)
    if ok:
        for r,j in enumerate(piv):x[j]=a[r,n]
    return rank,ok,x

def erasure_pilot(rng):
    n=8
    while True:
        f=rng.integers(-3,4,n,dtype=np.int64);g=rng.integers(-3,4,n,dtype=np.int64)
        rank,ok,h=solve_mod(negacyclic_matrix(f),g,Q)
        if ok and rank==n:break
    H=negacyclic_matrix(h);A=np.column_stack([H,-np.eye(n,dtype=np.int64)]);s=np.concatenate([f,g])
    assert np.all((A@s)%Q==0)
    checks=[]
    for m in [4,8,10]:
        if m==4:E=np.arange(n,n+4)
        elif m==8:E=np.arange(n,2*n)
        else:E=np.concatenate([np.arange(n,2*n),np.arange(2)])
        K=np.setdiff1d(np.arange(2*n),E)
        r,ok,u=solve_mod(A[:,E],-A[:,K]@s[K],Q)
        checks.append({"erased":m,"rank":r,"consistent":bool(ok),"modular_solution_count":str(Q**(m-r)),"original_is_solution":bool(np.all((A[:,E]@s[E]+A[:,K]@s[K])%Q==0))})
    wrong=s.copy();wrong[0]+=1
    E=np.arange(n,2*n);K=np.arange(n)
    r,ok,u=solve_mod(A[:,E],-A[:,K]@wrong[K],Q)
    forged=wrong.copy();forged[E]=u
    square={"erased":n,"rank":r,"consistent":bool(ok),"same_as_secret_mod_q":bool(np.all((forged-s)%Q==0)),"public_relation_passes":bool(np.all(A@forged%Q==0)),"small_coefficient_bound_3_passes":bool(np.all(np.minimum(u,Q-u)<=3))}
    E=np.arange(n,n+4);K=np.setdiff1d(np.arange(2*n),E)
    r,ok,u=solve_mod(A[:,E],-A[:,K]@wrong[K],Q)
    return {"label":"toy n=8 synthetic bounded integers, not Mitaka key generation","n":n,"q":Q,"valid_secret":s.tolist(),"h":h.tolist(),"correct_trusted_cases":checks,"wrong_trusted_square":square,"wrong_trusted_overdetermined":{"erased":4,"rank":r,"consistent":bool(ok)},"caveat":"Overdetermined inconsistency here is an observed example, not a universal guarantee."}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--source',type=Path,default=ROOT/'fixture512.json');args=parser.parse_args()
    raw=args.source.read_text()
    fixture=json.loads(raw)
    polys=[np.array(fixture[name],dtype=np.int64) for name in ['f','g','F','G']]
    assert all(len(p)==512 for p in polys)
    f,g,F,G=polys;n=len(f)
    # Exact negacyclic relation on the public benchmark fixture.
    det=negacyclic_matrix(f)@G-negacyclic_matrix(g)@F
    assert np.array_equal(det,np.array([Q]+[0]*(n-1)))
    # Evaluation at every odd 2n-th root; canonical order differs from reference FFT.
    def ev(p): return np.fft.ifft(p*np.exp(1j*np.pi*np.arange(n)/n))*n
    fh,gh,Fh,Gh=map(ev,polys)
    S=abs(fh)**2+abs(gh)**2
    mu=(Fh*np.conj(fh)+Gh*np.conj(gh))/S
    tF=Fh-mu*fh;tG=Gh-mu*gh
    d2=abs(tF)**2+abs(tG)**2
    beta20=np.conj(tF)/d2;beta21=np.conj(tG)/d2
    vals=np.concatenate([fh[:n//2].real,fh[:n//2].imag,gh[:n//2].real,gh[:n//2].imag])
    assert np.max(abs(vals))<BND
    assert float(S.min()) >= Q**2*1.7424/89985.416
    assert float(S.max()) <= 89985.416/1.7424
    signs=np.concatenate([np.ones(n),-np.ones(n)])
    # Deterministically sample 128 of 1024 scalar words, then five independent noise replicas.
    rng=np.random.default_rng(SEED);idx=np.sort(rng.choice(len(vals),128,replace=False));vals=vals[idx].copy();signs=signs[idx].copy()
    out={"seed":SEED,"numpy_version":np.__version__,"scope":"public benchmark fixture, recomputed NumPy FFT; prefix-only synthetic noise; no full key recovery","n":n,"q":Q,"fixture_sha256":hashlib.sha256(raw.encode()).hexdigest(),"prefix_bits":PREFIX,"candidate_hamming_radius":2,"interval_generated_method":"same x support; exhaustive y-prefix image intervals with one-nextafter outward padding; no observed-y radius truncation","bound_abs_component":BND,"bound_status":"public sampler feasibility sqrt(SIGMA_SQUARE/R_SQUARE), with full spectral feasibility checked on fixture","selected_scalar_indices":idx.tolist(),"exact_ntru_identity":True,"numeric_identity_errors":{"beta20_plus_g_over_q_maxabs":float(np.max(abs(beta20+gh/Q))),"beta21_minus_f_over_q_maxabs":float(np.max(abs(beta21-fh/Q))),"gso_norm_product_relative_max":float(np.max(abs(S*d2/Q**2-1)))},"generated_interval_edge_checks":check_generated_interval_edges(),"prefix_experiment":pair_prefix_pilot(vals,signs,rng),"erasure_experiment":erasure_pilot(rng)}
    (ROOT/'results.json').write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps({"identities":out['numeric_identity_errors'],"prefix_experiment":out['prefix_experiment'],"erasure_experiment":out['erasure_experiment']},indent=2))
if __name__=='__main__':main()
