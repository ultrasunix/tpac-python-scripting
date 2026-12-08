import unittest, tempfile, pathlib, numpy as np, base64
from types import SimpleNamespace
from fmc_buffer import Matrix,decode
from fmc_config import build,verify
from tpac_config_reference import parse_setup
from tfm import reconstruct
import fmc_settings as e
class TestFMC(unittest.TestCase):
 def test_config(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=pathlib.Path(tmp)/'setup.txt';build(e,p);c=parse_setup(p);self.assertEqual(c.getint('Root','EnableFMC'),1);self.assertEqual(c.getint('Root','CycleCount'),e.ELEMENT_COUNT);self.assertEqual(c.get('Cycle:1\\Pulser','Element'),'1')
 def test_compact_export(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=pathlib.Path(tmp)/'setup.txt';build(e,p);c=parse_setup(p);n=e.ELEMENT_COUNT
   for section in list(c.sections()):
    if section.startswith('Cycle:') and not section.startswith('Cycle:0'):c.remove_section(section)
   c['Root'].update(CycleCount='1',FMCPulserStart='0',FMCPulserStop=str(n-1),FMCPulserStep='1',NegativePulseVoltage='100 V')
   c['Cycle:0\\Receiver'].update({'Element.count':str(n),'Element':';'.join(map(str,range(n)))})
   with p.open('w') as f:c.write(f,space_around_delimiters=False)
   verify(p,e)
   c['Root']['FMCPulserStop']='-1'
   with p.open('w') as f:c.write(f,space_around_delimiters=False)
   with self.assertRaises(RuntimeError):verify(p,e)
 def test_matrix(self):
  import struct
  buf=b''.join(struct.pack('<iiQQi',i,j,7,100,0)+bytes([i*2+j]*3) for i,j in [(1,1),(0,1),(1,0),(0,0)])
  rows=decode(base64.b64encode(buf).decode(),3);m=Matrix(2,3)
  for r in rows:m.add(r)
  self.assertTrue(m.done);np.testing.assert_array_equal(m.rf[:,:,0],[[0,1],[2,3]])
 def test_duplicate(self):
  import struct
  r=decode(base64.b64encode(struct.pack('<iiQQi',0,0,7,100,0)+b'\x01'*3).decode(),3)[0];m=Matrix(2,3);m.add(r)
  with self.assertRaises(ValueError):m.add(r)
 def test_tfm(self):
  fs=50e6;c=6320.;pos=np.arange(-3.5,4)*.0006; x=np.arange(-.006,.0061,.0005);z=np.arange(.012,.0281,.0005);t=np.arange(501)/fs; xx=.001;zz=.020
  tau=np.hypot(pos-xx,zz)/c;dt=t[None,None,:]-(tau[:,None]+tau[None,:])[:,:,None];rf=np.cos(2*np.pi*5e6*dt)*np.exp(-(dt/.25e-6)**2)
  im,cov=reconstruct(rf,fs,pos,pos,x,z,c);i,j=np.unravel_index(np.argmax(abs(im)),im.shape);self.assertLessEqual(abs(x[j]-xx),.00051);self.assertLessEqual(abs(z[i]-zz),.00051)
if __name__=='__main__':unittest.main()
