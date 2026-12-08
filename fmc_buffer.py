import numpy as np
import base64

def decode(text,n):
    dtype=np.dtype([('cycle','<i4'),('element','<i4'),('sequence','<u8'),('timestamp','<u8'),('sat_buffer','<i4'),('rf','i1',(n,))])
    return np.frombuffer(base64.b64decode(text,validate=True),dtype=dtype)

class Matrix:
    def __init__(self,n,points):
        self.n=n; self.rf=np.zeros((n,n,points),np.int8); self.valid=np.zeros((n,n),bool); self.seq=None; self.meta=[]; self.discarded=0
    def add(self,row):
        seq=int(row['sequence']); tx=int(row['cycle']); rx=int(row['element'])
        if not(0<=tx<self.n and 0<=rx<self.n):raise ValueError('Invalid FMC coordinates')
        if self.seq is None:self.seq=seq
        if seq!=self.seq:
            if self.done:return
            # Initial partial sequence may occur if acquisition begins mid-sequence.
            if self.discarded or seq!=self.seq+1:raise ValueError('Incomplete/discontinuous FMC sequence')
            self.discarded+=1; self.valid.fill(False); self.meta.clear(); self.seq=seq
        if self.valid[tx,rx]:raise ValueError('Duplicate Tx/Rx in same sequence')
        self.rf[tx,rx]=row['rf'];self.valid[tx,rx]=True
        self.meta.append(dict(cycle=tx,fmc_element=rx,sequence=seq,timestamp_raw=int(row['timestamp']),sat_buffer_present=bool(row['sat_buffer'])))
    @property
    def done(self):return bool(self.valid.all())

class Session:
    """Collect consecutive complete matrices; retain initial partial records separately."""
    def __init__(self,n,points,target):
        if target<1:raise ValueError('Invalid matrix target')
        self.n=n;self.points=points;self.target=target
        self.current=Matrix(n,points);self.complete=[];self.completed_at=[];self.partial=[]
    @property
    def done(self):return len(self.complete)==self.target
    def add(self,row,elapsed):
        if self.done:return
        seq=int(row['sequence']);m=self.current
        if m.seq is not None and seq!=m.seq:
            if self.complete or self.partial or seq!=m.seq+1:
                raise ValueError('Incomplete/discontinuous FMC sequence')
            self.partial.append(m);self.current=m=Matrix(self.n,self.points)
        if m.seq is None and self.complete and seq!=self.complete[-1].seq+1:
            raise ValueError('Duplicate or skipped FMC sequence')
        m.add(row)
        if m.done:
            self.complete.append(m);self.completed_at.append(float(elapsed));self.current=Matrix(self.n,self.points)

def quality(rf,threshold=2):
    a=np.asarray(rf,dtype=np.int16)
    if a.ndim!=3:raise ValueError('Expected Tx/Rx/sample matrix')
    peak=np.max(np.abs(a),axis=-1);ptp=np.ptp(a,axis=-1)
    rails=np.count_nonzero((a==127)|(a==-128),axis=-1)
    return dict(peak=peak,ptp=ptp,empty=ptp<=threshold,rail_counts=rails)
