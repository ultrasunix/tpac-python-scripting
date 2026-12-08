import unittest
import numpy as np
from fmc_buffer import Session,quality
class TestSession(unittest.TestCase):
 def row(self,s,i,j):
  return dict(sequence=s,cycle=i,element=j,timestamp=s*100+i*10+j,sat_buffer=0,rf=np.array([0,3,-3],np.int8))
 def fill(self,obj,s):
  for i in range(3):
   for j in range(3):obj.add(self.row(s,i,j),s*.3)
 def test_three(self):
  m=Session(3,3,3)
  for s in range(3):self.fill(m,s)
  self.assertTrue(m.done);self.assertEqual([x.seq for x in m.complete],[0,1,2]);self.assertEqual(len(m.complete),3)
 def test_partial(self):
  m=Session(3,3,2);m.add(self.row(4,2,2),0);self.fill(m,5);self.fill(m,6);self.assertTrue(m.done);self.assertEqual(len(m.partial),1)
 def test_missing(self):
  m=Session(3,3,3);self.fill(m,0);m.add(self.row(1,0,0),0)
  with self.assertRaises(ValueError):m.add(self.row(2,0,0),0)
 def test_duplicate_sequence(self):
  m=Session(3,3,2);self.fill(m,0)
  with self.assertRaises(ValueError):m.add(self.row(0,0,0),0)
 def test_quality(self):
  q=quality(np.array([[[0,1,0],[127,-128,0]]],np.int8));self.assertEqual(q['empty'].tolist(),[[True,False]]);self.assertEqual(q['rail_counts'].tolist(),[[0,2]]);self.assertEqual(q['peak'].tolist(),[[1,128]])
