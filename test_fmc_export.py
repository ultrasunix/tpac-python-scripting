import unittest, tempfile
from pathlib import Path
from types import SimpleNamespace
import configparser
from fmc_config import verify, receiver_elements
from tpac_config_reference import parse_setup

class TestSegmentedExport(unittest.TestCase):
    def fixture(self, n):
        c=configparser.ConfigParser(interpolation=None); c.optionxform=str
        c['Root']={'EnableFMC':'1','CycleCount':'1','FMCPulserStart':'0','FMCPulserStop':str(n-1),'FMCPulserStep':'1','NegativePulseVoltage':'100 V'}
        c['Cycle:0']={'Start':'0 us','Range':'50 us','PointFactor':'2','GainAnalog':'20 dB','GainDigital':'0 dB','FilterIndex':'1','GateCount':'0','TimeSlot':'100000 us','CompressionType':'Decimation','Rectification':'Signed'}
        c['Cycle:0\\Pulser']={'Element.count':'1','Element':'0','Width':'0.1 us','Delay':'0 us','WedgeDelay':'0 us','CenterDelay':'0 us'}
        r='Cycle:0\\Receiver'; c[r]={'Element.count':str(n)}
        for i in reversed(range(0,n,8)): c[r][f'Element_{i}']=';'.join(map(str,range(i,min(i+8,n))))
        return c,r
    def check(self,c,n):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'export.txt'
            with p.open('w') as f:c.write(f)
            return verify(p,SimpleNamespace(ELEMENT_COUNT=n,GAIN_DB=20,SLOT_US=100000))
    def test_32(self): self.check(self.fixture(32)[0],32)
    def test_64(self): self.check(self.fixture(64)[0],64)
    def test_missing_block(self):
        c,r=self.fixture(32); del c[r]['Element_8']
        with self.assertRaises(RuntimeError): self.check(c,32)
    def test_wrong_order(self):
        c,r=self.fixture(32); c[r]['Element_0']='1;0;2;3;4;5;6;7'
        with self.assertRaises(RuntimeError): self.check(c,32)
    def test_duplicate(self):
        c,r=self.fixture(32); c[r]['Element_0']='0;0;2;3;4;5;6;7'
        with self.assertRaises(RuntimeError): self.check(c,32)
    def test_mixed(self):
        c,r=self.fixture(32); c[r]['Element']=';'.join(map(str,range(32)))
        with self.assertRaises(RuntimeError): self.check(c,32)
