import unittest
from types import SimpleNamespace
import numpy as np
from fn_tfm_numba import NumbaTFM, reconstruct_offline, numba


def config(**kw):
    d=dict(no_elements=4,sample_freq=50e6,pitch=.3,ph_velocity=6418.,time_zero=-.3,x_size=4.,z_size=10.,x_offset=0.,z_offset=0.,pixel_size=.25,filter_on=True,pass_filter_range=(2.5e6,7.5e6),blank_us=1.5,taper_us=1.,angle_limit=0.,chunk_pixels=32,tfm_backend='numba',imaging_algorithm='tfm',interpolation='linear',numba_threads=min(4,numba.config.NUMBA_NUM_THREADS))
    d.update(kw); return SimpleNamespace(**d)


@unittest.skipIf(numba is None,'Numba not installed')
class AcceleratedTests(unittest.TestCase):
    def test_reference(self):
        rf=np.random.default_rng(10).normal(size=(4,4,301)).astype(np.float32)
        for angle in (0.,35.,60.):
            u=config(angle_limit=angle); e=NumbaTFM(u,301); e.warmup(); x,z,img,cov=e.reconstruct_full(rf)
            u.tfm_backend='numpy'; _,_,ref,refcov=reconstruct_offline(u,rf,u.sample_freq)
            np.testing.assert_allclose(img,ref,rtol=2e-4,atol=1e-6)
            np.testing.assert_array_equal(cov,refcov)
    def test_algorithms(self):
        rf=np.random.default_rng(20).normal(size=(4,4,301)).astype(np.float32)
        for method in ('cf_tfm','phase_tfm','incoherent'):
            for interp in ('linear','nearest'):
                u=config(imaging_algorithm=method,interpolation=interp); e=NumbaTFM(u,301)
                _,_,img,cov=e.reconstruct_full(rf); self.assertTrue(np.isfinite(img).all()); self.assertTrue((cov<=16).all()); self.assertEqual(cov[0,8],0)
                _,_,zero,_=e.reconstruct_full(np.zeros_like(rf)); self.assertFalse(np.any(zero))
    def test_coherence(self):
        from fn_tfm_numba import _das
        g=np.ones((4,4),np.complex64); tx=np.array([0,0,1,1]); rx=np.array([0,1,0,1]); tau=np.ones((1,2)); valid=np.ones((1,2),bool)
        for method in (1,2,3):
            out=np.zeros(1,np.complex64); cov=np.zeros(1,np.int32)
            _das(g,tx,rx,tau,valid,1.,0.,2,method,0,out,cov); self.assertAlmostEqual(abs(out[0]),1.)
            g[2:]=-1
            _das(g,tx,rx,tau,valid,1.,0.,2,method,0,out,cov); self.assertAlmostEqual(abs(out[0]),1. if method==3 else 0.)
            g[:]=1
