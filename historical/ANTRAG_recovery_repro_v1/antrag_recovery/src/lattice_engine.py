"""Exact-f-hint/sample-reduced NTRU CVP and safe projected spectral enumeration.

No truth-dependent radius or hint values are generated here. Benchmarks explicitly
supply oracle hints to isolate the conditional lattice stage. The safe branch
filter is |fhat|^2 <= alpha^2*q, a necessary projection of the annulus; it is NOT
the full annulus, which is verified after public-key completion at leaves.
"""
from __future__ import annotations
import time
from dataclasses import dataclass
import numpy as np
from fpylll import IntegerMatrix, LLL


def negacyclic_matrix(h):
    h=np.asarray(h,dtype=np.int64); n=len(h)
    i=np.arange(n)[:,None]; j=np.arange(n)[None,:]
    return h[(i-j)%n]*np.where(i>=j,1,-1)


def centered(x,q):
    return (np.asarray(x,dtype=np.int64)+q//2)%q-q//2


def embedding(x):
    n=len(x)
    return np.fft.fft(np.asarray(x)*np.exp(-1j*np.pi*np.arange(n)/n))[:n//2]


def spectral_energy(f,g):
    return np.abs(embedding(f))**2+np.abs(embedding(g))**2


def build_instance(h,known_f,unknown,samples,q=12289,center_f=None,center_g=None):
    """Return row basis B, target t, known contribution and full H.

    known_f is zero at unknown indices. Lattice vector (u,v) satisfies
    v=A u mod q. Target is (center_f, center_g - c), c=H known_f.
    A correct vector has v=g[samples]-c (no reduction of this expression).
    """
    n=len(h); unknown=np.asarray(unknown,dtype=int); samples=np.asarray(samples,dtype=int)
    d=len(unknown); m=len(samples); H=negacyclic_matrix(h)
    A=centered(H[np.ix_(samples,unknown)],q)
    c=centered(H[samples]@np.asarray(known_f,dtype=np.int64),q)
    B=np.zeros((d+m,d+m),dtype=np.int64)
    B[:d,:d]=np.eye(d,dtype=np.int64); B[:d,d:]=A.T
    B[d:,d:]=q*np.eye(m,dtype=np.int64)
    t=np.r_[np.zeros(d) if center_f is None else center_f,
            (np.zeros(m) if center_g is None else center_g)-c].astype(float)
    return B,t,c,H


def reduce_basis(B,delta=.99):
    t=time.perf_counter()
    M=IntegerMatrix.from_matrix(B.tolist()); LLL.reduction(M,delta=delta)
    return np.array([[M[i,j] for j in range(M.ncols)] for i in range(M.nrows)],dtype=np.int64),time.perf_counter()-t


def gram_schmidt(B):
    # Stable QR of transpose: B rows = R.T @ Q.T, positive GS diagonals.
    Q,R=np.linalg.qr(np.asarray(B,float).T)
    sg=np.where(np.diag(R)>=0,1.,-1.)
    Q=Q*sg[None,:]; R=sg[:,None]*R
    rt=R.T; norms=np.diag(R)**2; mu=rt/np.diag(R)[None,:]
    return Q.T,mu,norms


def babai(B,target):
    Q,mu,norms=gram_schmidt(B); d=len(B)
    tc=Q@target/np.sqrt(norms); z=np.zeros(d,dtype=np.int64)
    for k in range(d-1,-1,-1):
        z[k]=int(np.rint(tc[k]-np.dot(z[k+1:],mu[k+1:,k])))
    return z@B


def enumerate_cvp(B,target,radius2,known_f,unknown,h,q=12289,alpha=1.15,
                  spectral_prune=False,node_limit=2_000_000,stop_first=True,
                  coefficient_bound=127):
    """Schnorr--Euchner sphere enumeration with mathematically valid projected filtering.

    The mathematical bound is safe; implementation uses float64 with a 1e-7
    spectral boundary padding, not formally certified interval arithmetic. Returned
    keys are checked by exact modular multiplication and all full annular bounds.
    Sphere/node limits are declared; hitting a limit is not mathematical failure.
    """
    start=time.perf_counter(); B=np.asarray(B,dtype=np.int64)
    D=B.shape[0]; d=len(unknown); n=len(known_f); unknown=np.asarray(unknown)
    H=negacyclic_matrix(h)
    Q,mu,norms=gram_schmidt(B); lengths=np.sqrt(norms)
    tc=Q@target/lengths; z=np.zeros(D,dtype=np.int64)
    delta=np.zeros(D); known_f=np.asarray(known_f,dtype=np.int64)
    omega=np.exp(-1j*np.pi*(2*np.arange(n//2)[:,None]+1)*unknown[None,:]/n)
    K=omega@Q[:,:d].T
    ef0=embedding(known_f)+omega@target[:d]
    a=np.cumsum(K.real**2,axis=1); b=np.cumsum(K.imag**2,axis=1)
    c=np.cumsum(K.real*K.imag,axis=1)
    gamma=np.zeros((n//2,D+1))
    gamma[:,1:]=np.sqrt(np.maximum(0,(a+b+np.sqrt((a-b)**2+4*c*c))/2))
    base_g=H@known_f
    HU=H[:,unknown]
    upper=np.sqrt(q)*alpha; lower2=q/(alpha*alpha); upper2=q*alpha*alpha
    stats=dict(nodes=0,leaves=0,spectral_cuts=0,box_cuts=0,annular_leaf_cuts=0,
               completed=False,node_limit=False,solutions=0)
    found=[]
    # Recursively retain only the Fourier center contributed by fixed GS axes.
    def rec(k,dist2,ef):
        if stats['nodes']>=node_limit:
            stats['node_limit']=True; return False
        rem=max(0.,radius2-dist2)
        if k<0:
            stats['leaves']+=1
            vec=z@B; f=known_f.copy(); f[unknown]+=vec[:d]
            if np.min(f)<-coefficient_bound-1 or np.max(f)>coefficient_bound:
                stats['box_cuts']+=1; return False
            g_probe=centered(base_g[:32]+HU[:32]@vec[:d],q)
            if np.min(g_probe)<-coefficient_bound-1 or np.max(g_probe)>coefficient_bound:
                stats['box_cuts']+=1; return False
            g=centered(base_g+HU@vec[:d],q)
            if np.min(g)<-coefficient_bound-1 or np.max(g)>coefficient_bound:
                stats['box_cuts']+=1; return False
            s=spectral_energy(f,g)
            if np.min(s)<lower2-1e-6 or np.max(s)>upper2+1e-6:
                stats['annular_leaf_cuts']+=1; return False
            stats['solutions']+=1; found.append((f,g,vec.copy()))
            return stop_first
        cen=tc[k]-np.dot(z[k+1:],mu[k+1:,k])
        span=np.sqrt(rem)/lengths[k]
        lo=int(np.ceil(cen-span-1e-10)); hi=int(np.floor(cen+span+1e-10))
        # nearest integer first; stable deterministic tie order
        order=sorted(range(lo,hi+1),key=lambda x:(abs(x-cen),x))
        for val in order:
            stats['nodes']+=1
            if stats['nodes']>node_limit:
                stats['node_limit']=True; return False
            z[k]=val; de=(val-cen)*lengths[k]; nd=dist2+de*de
            if nd>radius2+1e-7: continue
            ef2=ef+K[:,k]*de
            if spectral_prune:
                rho=np.sqrt(max(0.,radius2-nd))
                if np.any(np.abs(ef2)-gamma[:,k]*rho>upper+1e-7):
                    stats['spectral_cuts']+=1; continue
            if rec(k-1,nd,ef2): return True
            if stats['node_limit']: return False
        return False
    stopped=rec(D-1,0.,ef0)
    stats['completed']=not stats['node_limit']
    stats['stopped_on_solution']=bool(stopped)
    stats['sphere_exhausted']=not stats['node_limit'] and not stopped
    stats['processed_nodes']=min(stats['nodes'],node_limit)
    stats['seconds']=time.perf_counter()-start
    return found,stats


def modular_rref(A,b,q):
    """RREF over prime field, return reduced augmented matrix and pivots."""
    A=np.asarray(A,dtype=np.int64)%q; b=np.asarray(b,dtype=np.int64)%q
    C=np.c_[A,b].copy(); r=0; piv=[]
    for j in range(A.shape[1]):
        nz=np.flatnonzero(C[r:,j])
        if not len(nz): continue
        k=r+int(nz[0]); C[[r,k]]=C[[k,r]]
        C[r]=C[r]*pow(int(C[r,j]),-1,q)%q
        for i in range(C.shape[0]):
            if i!=r and C[i,j]: C[i]=(C[i]-C[i,j]*C[r])%q
        piv.append(j);r+=1
        if r==C.shape[0]:break
    if np.any((np.all(C[:,:-1]==0,axis=1))&(C[:,-1]!=0)):
        raise ValueError('inconsistent affine hints')
    return C[:r],piv


def build_exact_g_instance(h,known_f,unknown,known_g_indices,known_g_values,q=12289,center_f=None):
    """Rank-d affine lattice from exact f and g hints; no sample g noise."""
    U=np.asarray(unknown); I=np.asarray(known_g_indices);d=len(U)
    H=negacyclic_matrix(h)
    b=np.asarray(known_g_values,dtype=np.int64)-H[I]@np.asarray(known_f,dtype=np.int64)
    C,P=modular_rref(H[np.ix_(I,U)],b,q); F=[j for j in range(d) if j not in P]
    B=np.zeros((d,d),dtype=np.int64);off=np.zeros(d,dtype=np.int64)
    for r,p in enumerate(P):
        B[r,p]=q;off[p]=int(centered(C[r,-1],q))
    for a,j in enumerate(F):
        B[len(P)+a,j]=1
        for r,p in enumerate(P):B[len(P)+a,p]=int(centered(-C[r,j],q))
    t=(np.zeros(d) if center_f is None else np.asarray(center_f))-off
    base=np.asarray(known_f,dtype=np.int64).copy();base[U]+=off
    return B,t,base,len(P)
