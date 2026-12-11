"""Storage adaptation for independent corrupted reads of exact byte copies.
This multiplies likelihoods before the same EC moment matching; it does not
change EC equations or create synthetic observations.
"""
import numpy as np
from scipy.special import expit
from .float_posterior import float_likelihood_nodes,_log_channel
def nodes_for_reads(observed,p01,p10,sigma,top_bits=6):
    obs=np.asarray(observed,np.uint64)
    if obs.ndim==1:return float_likelihood_nodes(obs,p01,p10,sigma,top_bits)
    copies,n=obs.shape
    center=int(np.floor(np.log2(sigma)))
    exponents=np.arange(max(-1022,center-40),min(1023,center+6)+1)
    scales=np.exp2(exponents.astype(float));high=np.arange(1<<top_bits,dtype=np.uint64)
    bottom=52-top_bits;shifts=np.arange(bottom,dtype=np.uint64)
    signs=obs>>np.uint64(63);exps=(obs>>np.uint64(52))&np.uint64(2047)
    highs=(obs>>np.uint64(bottom))&np.uint64((1<<top_bits)-1)
    low=(obs[:,:,None]>>shifts)&np.uint64(1)
    logodds=np.where(low,np.log((1-p10)/p01),np.log(p10/(1-p01))).sum(axis=0)
    prob=expit(logodds);w=np.exp2(shifts.astype(float)-52)
    mu=prob@w;var=(prob*(1-prob))@(w*w)
    fraction=1+high[None,:].astype(float)/(1<<top_bits)+mu[:,None]
    absolute=scales[None,:,None]*fraction[:,None,:]
    within=np.broadcast_to((scales[None,:]**2*var[:,None])[:,:,None],absolute.shape)
    lower=np.broadcast_to(scales[None,:,None]*(1+high[None,None,:]/(1<<top_bits)),absolute.shape)
    upper=lower+scales[None,:,None]/(1<<top_bits)
    exp_log=sum(_log_channel((exponents+1023).astype(np.uint64)[None,:],exps[k,:,None],11,p01,p10) for k in range(copies))
    high_log=sum(_log_channel(high[None,:],highs[k,:,None],top_bits,p01,p10) for k in range(copies))
    sign_log=sum(_log_channel(np.array([0,1],np.uint64)[None,:],signs[k,:,None],1,p01,p10) for k in range(copies))
    log_measure=exp_log[:,:,None]+high_log[:,None,:]+np.log(scales)[None,:,None]-top_bits*np.log(2)
    return dict(nodes=np.stack((absolute,-absolute),axis=1).reshape(n,-1),
                within_var=np.stack((within,within),axis=1).reshape(n,-1),
                log_measure=(log_measure[:,None,:,:]+sign_log[:,:,None,None]).reshape(n,-1),
                lower=np.stack((lower,-upper),axis=1).reshape(n,-1),
                upper=np.stack((upper,-lower),axis=1).reshape(n,-1))
