"""Independent small exact checks for channel orientation and affine lattices."""
import unittest
import numpy as np
from hints import VALUES, noise_bytes, posterior_table, solve_modular_overdetermined
from lattice_engine import modular_rref, build_exact_g_instance, negacyclic_matrix

class IndependentChecks(unittest.TestCase):
    def test_channel_against_scalar_bit_counts(self):
        p10,p01=.13,.007
        prior=np.arange(1,257,dtype=float);prior/=prior.sum()
        table=posterior_table(prior,p10,p01)
        channel=np.empty((256,256))
        for y in range(256):
            for a in range(256):
                true=(a-128)%256
                n10=(true&(~y&255)).bit_count()
                n01=((~true&255)&y).bit_count()
                n11=(true&y).bit_count()
                n00=((~true&255)&(~y&255)).bit_count()
                channel[y,a]=p10**n10*p01**n01*(1-p10)**n11*(1-p01)**n00
        expected=channel*prior
        expected/=expected.sum(axis=1,keepdims=True)
        self.assertLess(np.max(abs(expected-table)),1e-14)
        self.assertLess(np.max(abs(channel.sum(axis=0)-1)),1e-14)

    def test_noise_extreme_channels(self):
        x=np.arange(-128,128,dtype=np.int16).astype(np.int8)
        rng=np.random.default_rng(42)
        self.assertTrue(np.array_equal(noise_bytes(x,0,0,rng),x))
        self.assertTrue(np.array_equal(noise_bytes(x,1,0,rng),np.zeros(256,dtype=np.int8)))
        self.assertTrue(np.array_equal(noise_bytes(x,0,1,rng),np.full(256,-1,dtype=np.int8)))
        self.assertTrue(np.array_equal(noise_bytes(x,1,1,rng),~x))

    def test_modular_solver_exhaustive_small_field(self):
        rng=np.random.default_rng(7);q=7
        candidates=np.array([(a,b) for a in range(q) for b in range(q)],dtype=np.int64)
        for _ in range(100):
            A=rng.integers(0,q,(3,2));b=rng.integers(0,q,3)
            actual=candidates[np.all((candidates@A.T)%q==b,axis=1)]
            status,solution,rank=solve_modular_overdetermined(A,b,q)
            if not len(actual): self.assertEqual(status,'inconsistent')
            elif len(actual)==1:
                self.assertEqual(status,'unique')
                self.assertTrue(np.array_equal(solution%q,actual[0]))
            else:self.assertEqual(status,'underdetermined')

    def test_affine_projected_lattice_exact_small_ring(self):
        # Small q permits exhaustive comparison independently of floating QR.
        q=7;n=4;h=np.array([1,2,3,4]);H=negacyclic_matrix(h)
        f=np.array([1,-1,2,0]);g=(H@f+q//2)%q-q//2
        U=np.array([0,1,3]);I=np.array([2]);known=f.copy();known[U]=0
        B,target,base,rank=build_exact_g_instance(h,known,U,I,g[I],q=q)
        self.assertEqual(rank,1)
        self.assertEqual(round(abs(np.linalg.det(B))),q)
        self.assertTrue(np.all((H[np.ix_(I,U)]@B.T)%q==0))
        self.assertTrue(np.all((H[I]@base-g[I])%q==0))
        for a in range(-3,4):
            for b in range(-3,4):
                for c in range(-3,4):
                    v=np.array([a,b,c]);candidate=known.copy();candidate[U]=v
                    expected=bool(np.all((H[I]@candidate-g[I])%q==0))
                    coords=np.linalg.solve(B.T,(v-base[U]).astype(float))
                    in_lattice=bool(np.max(abs(coords-np.rint(coords)))<1e-8)
                    self.assertEqual(expected,in_lattice)

if __name__=='__main__':unittest.main()
