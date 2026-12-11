"""Meaningful construction/containment checks; uses held-out development keys."""
import unittest
from pathlib import Path
import numpy as np
from lattice_engine import *
DATA=np.load(Path(__file__).resolve().parents[1]/'data/keys.npz')

class LatticeTests(unittest.TestCase):
 def test_public_matrix_and_embedding(self):
  for k in [200,210,220]:
   f=DATA['f'][k].astype(np.int64);g=DATA['g'][k].astype(np.int64);h=DATA['h'][k]
   self.assertTrue(np.all((negacyclic_matrix(h)@f-g)%12289==0))
   z=spectral_energy(f,g)
   self.assertGreaterEqual(z.min()+1e-7,12289/1.15**2)
   self.assertLessEqual(z.max()-1e-7,12289*1.15**2)
 def test_affine_qary_basis_and_true_path(self):
  rng=np.random.default_rng(911)
  for k in range(200,220):
   f=DATA['f'][k].astype(np.int64);g=DATA['g'][k].astype(np.int64);h=DATA['h'][k]
   for d,m in [(8,2),(16,4),(32,10)]:
    U=np.sort(rng.choice(512,d,replace=False));I=np.sort(rng.choice(512,m,replace=False))
    known=f.copy();known[U]=0
    B,t,base,r=build_exact_g_instance(h,known,U,I,g[I]);H=negacyclic_matrix(h)
    self.assertEqual(r,m)
    self.assertTrue(np.all((H[np.ix_(I,U)]@B.T)%12289==0))
    self.assertTrue(np.all((H[I]@base-g[I])%12289==0))
    self.assertAlmostEqual(np.linalg.slogdet(B)[1],m*np.log(12289),places=7)
    Br,_=reduce_basis(B)
    sol=np.linalg.solve(Br.T,(f[U]-base[U]).astype(float))
    self.assertLess(np.max(np.abs(sol-np.rint(sol))),1e-7)
    self.assertTrue(np.array_equal(np.rint(sol).astype(np.int64)@Br,f[U]-base[U]))
    # Certified-projection bound along the *actual* true solution path.
    Q,mu,norms=gram_schmidt(Br);lengths=np.sqrt(norms)
    z=np.rint(sol).astype(np.int64);tc=Q@t/lengths
    omega=np.exp(-1j*np.pi*(2*np.arange(256)[:,None]+1)*U[None,:]/512)
    K=omega@Q.T;ef=embedding(base)+omega@t
    radius2=float(np.dot(f[U],f[U]));dist=0.
    for j in range(d-1,-1,-1):
     de=(z[j]-tc[j]+np.dot(z[j+1:],mu[j+1:,j]))*lengths[j]
     dist+=de*de;ef+=K[:,j]*de
     rem=max(0.,radius2-dist)
     # exact 2xj operator norm, computed independently by SVD.
     if j:
      gam=np.linalg.norm(np.stack([K[:,:j].real,K[:,:j].imag],axis=1),ord=2,axis=(1,2))
     else: gam=np.zeros(256)
     self.assertLessEqual(np.max(np.abs(ef)-gam*np.sqrt(rem)),np.sqrt(12289)*1.15+1e-5)
 def test_direct_rank_equals_unknowns(self):
  f=DATA['f'][200].astype(np.int64);g=DATA['g'][200].astype(np.int64);h=DATA['h'][200]
  U=np.arange(12);I=np.arange(12);known=f.copy();known[U]=0
  B,t,base,r=build_exact_g_instance(h,known,U,I,g[I]);self.assertEqual(r,12)
  self.assertTrue(np.array_equal(base[U],f[U]))
 def test_pruned_and_unpruned_real_recovery(self):
  f=DATA['f'][201].astype(np.int64);g=DATA['g'][201].astype(np.int64);h=DATA['h'][201]
  U=np.arange(8);I=np.arange(3);known=f.copy();known[U]=0
  B,t,base,r=build_exact_g_instance(h,known,U,I,g[I]);Br,_=reduce_basis(B)
  for pruning in [False,True]:
   sol,stats=enumerate_cvp(Br,t,8*40,base,U,h,spectral_prune=pruning,node_limit=100000)
   self.assertTrue(sol)
   self.assertTrue(np.array_equal(sol[0][0],f));self.assertTrue(np.array_equal(sol[0][1],g))

 def test_exhaustive_small_dimension_solution_sets(self):
  for key in range(200,206):
   f=DATA['f'][key].astype(np.int64);g=DATA['g'][key].astype(np.int64);h=DATA['h'][key]
   U=np.array([0,1]);base=f.copy();base[U]=0
   allsets=[]
   for prune in [False,True]:
    sols,st=enumerate_cvp(np.eye(2,dtype=np.int64),np.zeros(2),256.,base,U,h,
                        spectral_prune=prune,node_limit=10000,stop_first=False)
    self.assertTrue(st['sphere_exhausted'])
    allsets.append({tuple(x[0]) for x in sols})
   self.assertEqual(allsets[0],allsets[1])
   self.assertIn(tuple(f),allsets[0])

if __name__=='__main__':unittest.main()
