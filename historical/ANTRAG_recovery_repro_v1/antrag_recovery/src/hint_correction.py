"""Repair one or two wrong hard-hint hypotheses by public-key syndromes.

The decoder sees only h, observed bytes, a channel likelihood/posterior table,
and a chosen hint mask. Truth is used only by the benchmark driver.
"""
from __future__ import annotations
import numpy as np
from hints import complete_from_hints, negacyclic_matrix


def hint_syndrome(h, known, values, q=12289, H=None):
    """Return s,C,indices with P b=s and corrected consistency s+C delta=0.

    D=H[known_g,unknown_f]; after eliminating unknown f, P spans the
    left nullspace of D. C columns correspond to known f||g positions.
    Row operations are exact in F_q; no floating point is used.
    """
    n=len(h);known=np.asarray(known,dtype=bool);values=np.asarray(values,dtype=np.int64)
    H=negacyclic_matrix(h,q) if H is None else H
    kf=np.flatnonzero(known[:n]);uf=np.flatnonzero(~known[:n]);kg=np.flatnonzero(known[n:])
    m=len(kg);d=len(uf)
    if m<=d:
        return {'status':'insufficient_checks'}
    D=H[np.ix_(kg,uf)]
    aug=np.column_stack((D,np.eye(m,dtype=np.int64)))
    rank=0
    for col in range(d):
        nz=np.flatnonzero(aug[rank:,col])
        if not len(nz):continue
        pivot=rank+int(nz[0]);aug[[rank,pivot]]=aug[[pivot,rank]]
        aug[rank,col:]=aug[rank,col:]*pow(int(aug[rank,col]),-1,q)%q
        factors=aug[:,col].copy();factors[rank]=0
        aug[:,col:]=(aug[:,col:]-factors[:,None]*aug[rank,col:][None,:])%q
        rank+=1
    if rank!=d:
        return {'status':'rank_deficient','rank':rank}
    P=aug[rank:,d:]
    if np.any(P@D%q):raise AssertionError('Projection is not a nullspace')
    rhs=(values[n+kg]-H[np.ix_(kg,kf)]@values[kf])%q
    s=P@rhs%q
    C=np.column_stack((-P@H[np.ix_(kg,kf)]%q,P))
    indices=np.r_[kf,n+kg]
    return {'status':'ok','syndrome':s,'matrix':C,'indices':indices,'checks':len(s),'rank':rank}


def annular_valid(candidate,q=12289,alpha=1.15,tolerance=1e-8):
    n=len(candidate)//2
    twist=np.exp(-1j*np.pi*np.arange(n)/n)
    fhat=np.fft.fft(np.asarray(candidate[:n])*twist)
    ghat=np.fft.fft(np.asarray(candidate[n:])*twist)
    s=np.abs(fhat)**2+np.abs(ghat)**2
    return bool(s.min()>=q/alpha**2-tolerance and s.max()<=q*alpha**2+tolerance)


def correct_hints(h, observed, posterior, known, guess=None, q=12289, alpha=1.15,
                  alternative_count=4,max_errors=2):
    """Hash one/two-error syndromes and score complete public/annular candidates.

    alternative_count means number of source-byte candidates *including MAP*
    kept at each hint. Errors whose true value lies outside that list cannot be
    repaired. All candidate selection is based on observed bytes only.
    """
    observed=np.asarray(observed,dtype=np.int8)
    rows=posterior[observed.view(np.uint8)]
    ordering=np.argsort(-rows,axis=1,kind='stable')[:,:alternative_count]
    guess=(ordering[:,0]-128).astype(np.int64) if guess is None else np.asarray(guess,dtype=np.int64)
    H=negacyclic_matrix(h,q)
    projected=hint_syndrome(h,known,guess,q,H)
    out={'status':projected['status'],'candidate':None,'options':0,'syndrome_matches':0,
         'checks':projected.get('checks',0),'repaired_hints':None}
    if projected['status']!='ok':return out
    s=projected['syndrome'];C=projected['matrix'];indices=projected['indices'];target=(-s)%q
    hypotheses=[]
    if not np.any(s):hypotheses.append((0.,()))
    options=[];lookup={}
    if max_errors>=1:
      for col,index in enumerate(indices):
        for encoded in ordering[index]:
          alternate=int(encoded)-128;delta=alternate-int(guess[index])
          if delta==0:continue
          cost=float(np.log(rows[index,int(guess[index])+128])-np.log(max(rows[index,encoded],1e-300)))
          syndrome=(C[:,col]*delta)%q
          option=(int(index),delta,cost,syndrome)
          k=len(options);options.append(option)
          lookup.setdefault(syndrome.astype('<i8').tobytes(),[]).append(k)
          if np.array_equal(syndrome,target):hypotheses.append((cost,(k,)))
    if max_errors>=2:
      for a,option in enumerate(options):
        complement=(target-option[3])%q
        for b in lookup.get(complement.astype('<i8').tobytes(),()):
          if b<=a or options[b][0]==option[0]:continue
          hypotheses.append((option[2]+options[b][2],(a,b)))
    out['options']=len(options);out['syndrome_matches']=len(hypotheses)
    best_score=float('inf');best=None;repaired=None
    for _,choices in sorted(hypotheses):
        adjusted=guess.copy()
        for choice in choices:
            index,delta,_,_=options[choice];adjusted[index]+=delta
        candidate=complete_from_hints(h,known,adjusted,q,H).get('candidate')
        if candidate is None or not annular_valid(candidate,q,alpha):continue
        score=float(-np.log(np.maximum(rows[np.arange(len(candidate)),candidate+128],1e-300)).sum())
        if score<best_score:
            best_score=score;best=candidate;repaired=len(choices)
    out['candidate']=best;out['status']='valid_candidate' if best is not None else 'no_candidate'
    out['repaired_hints']=repaired
    out['negative_log_posterior']=None if best is None else best_score
    return out
