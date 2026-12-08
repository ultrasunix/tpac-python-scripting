"""Cached direct L-L TFM, matching the V1.6.2 offline reconstruction."""
import numpy as np
from scipy.signal import hilbert
from fn_tfm import preprocess_rf

class CachedLiveTFM:
    def __init__(self, u, nt):
        self.u = u
        self.nt = nt
        n = u.no_elements
        self.i, self.j = np.triu_indices(n)
        self.off = self.i != self.j
        self.rows = np.arange(len(self.i))[:, None]
        self.x = np.linspace(u.x_offset-u.x_size/2,u.x_offset+u.x_size/2,int(np.ceil(u.x_size/u.pixel_size))+1)
        self.z = np.linspace(u.z_offset,u.z_offset+u.z_size,int(np.ceil(u.z_size/u.pixel_size))+1)
        X,Z = np.meshgrid(self.x,self.z)
        self.shape = X.shape
        self.tiles = []
        pos = (np.arange(n)-(n-1)/2)*u.pitch
        dtype = np.uint16 if nt <= 65536 else np.int32
        for k in range(0,X.size,u.chunk_pixels):
            sl = slice(k,min(k+u.chunk_pixels,X.size))
            dx = X.ravel()[sl][None,:]-pos[:,None]
            zz = Z.ravel()[sl][None,:]
            tau = np.hypot(dx,zz)*1e-3/u.ph_velocity
            q = (tau[self.i]+tau[self.j]+u.time_zero*1e-6)*u.sample_freq
            valid = (q>=0)&(q<nt-1)
            if u.angle_limit:
                angles=np.degrees(np.arctan2(np.abs(dx),zz))
                valid &= (angles[self.i]<=u.angle_limit)&(angles[self.j]<=u.angle_limit)
            idx=np.clip(np.floor(q),0,nt-2).astype(dtype)
            w=(q-idx).astype(np.float32)
            w[~valid]=0
            self.tiles.append((sl,idx,w,valid))
        self.bytes=sum(idx.nbytes+w.nbytes+valid.nbytes for _,idx,w,valid in self.tiles)

    def reconstruct(self, rf):
        u=self.u
        n=u.no_elements
        if rf.shape != (n,n,self.nt) or not np.isfinite(rf).all():
            raise ValueError('Invalid FMC shape or values')
        g=rf[self.i,self.j].astype(np.float32)
        g[self.off]+=rf[self.j[self.off],self.i[self.off]]
        g=preprocess_rf(g,u.sample_freq,passband_hz=u.pass_filter_range if u.filter_on else None,blank_us=u.blank_us,taper_us=u.taper_us)
        g=hilbert(g,axis=-1).astype(np.complex64)
        out=np.zeros(np.prod(self.shape),np.complex64)
        for sl,idx,w,valid in self.tiles:
            v=g[self.rows,idx]
            v+=(g[self.rows,idx+1]-v)*w
            v[~valid]=0
            out[sl]=v.sum(axis=0)/n**2
        return self.x,self.z,out.reshape(self.shape)
