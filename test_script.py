import unittest,tempfile
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from fmc_config import build
from tpac_config_reference import parse_setup
from fn_tfm import fn_tfm
class ScriptTests(unittest.TestCase):
    def test_100hz(self):
        e=SimpleNamespace(ELEMENT_COUNT=64,SAMPLE_HZ=50e6,RANGE_US=50,GAIN_DB=20,PULSE_WIDTH_NS=100,SLOT_US=10000,REPORTED_VOLTAGE_V=100)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.txt';self.assertEqual(build(e,p),(64,2501));c=parse_setup(p)
            self.assertTrue(all(c[f'Cycle:{i}']['TimeSlot']=='10000.000000 us' for i in range(64)))
    def test_focus_and_chunk(self):
        n=8;fs=50e6;c=6418.;p=.3;pos=(np.arange(n)-(n-1)/2)*p; t=np.arange(501)/fs
        tau=np.hypot(pos-1,20)*1e-3/c;dt=t-(tau[:,None]+tau[None,:])[:,:,None];rf=np.cos(2*np.pi*5e6*dt)*np.exp(-(dt/.25e-6)**2)
        args=(rf,fs,p,c,0,6,8,.25,0,16,(2.5e6,7.5e6),30)
        x,z,im,cov=fn_tfm(*args,chunk_pixels=13);_,_,im2,_=fn_tfm(*args,chunk_pixels=128)
        np.testing.assert_allclose(im,im2,atol=1e-6);i,j=np.unravel_index(abs(im).argmax(),im.shape);self.assertLessEqual(abs(x[j]-1),.25);self.assertLessEqual(abs(z[i]-20),.25)
    def test_angle(self):
        rf=np.ones((3,3,501));args=(rf,50e6,.3,6418,0,2,2,.5,10,10)
        *_,c=fn_tfm(*args,angle_limit_deg=5);self.assertEqual(c.max(),0)
if __name__=='__main__': unittest.main()
