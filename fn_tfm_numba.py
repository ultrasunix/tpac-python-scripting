"""Direct contact imaging; linear DAS adapted from ARIM im/das.py.
Copyright (c) 2016-2025 arim contributors. See ARIM_LICENSE.txt.
Additional TPAC geometry, coherence and boundary handling are local adaptations.
"""
import time
import numpy as np
from scipy.signal import hilbert
from fn_tfm import preprocess_rf, fn_tfm

try:
    import numba
except ImportError:
    numba = None


def validate_backend(u):
    backend = getattr(u, 'tfm_backend', 'numba')
    method = getattr(u, 'imaging_algorithm', 'tfm')
    interpolation = getattr(u, 'interpolation', 'linear')
    if backend not in ('numpy', 'numba') or method not in ('tfm','cf_tfm','phase_tfm','incoherent') or interpolation not in ('linear','nearest'):
        raise ValueError('Invalid imaging backend, algorithm or interpolation')
    if backend == 'numpy' and (method != 'tfm' or interpolation != 'linear'):
        raise ValueError('NumPy reference supports linear conventional TFM only')
    if backend == 'numba':
        if numba is None: raise RuntimeError('Install Numba or select tfm_backend="numpy"')
        threads = getattr(u,'numba_threads',4)
        if type(threads) is not int or not 1 <= threads <= numba.config.NUMBA_NUM_THREADS:
            raise ValueError(f'numba_threads must be 1–{numba.config.NUMBA_NUM_THREADS}')
    return backend, method, interpolation


def image_title(u):
    return {'tfm':'Direct L-L TFM','cf_tfm':'Direct L-L CF-TFM','phase_tfm':'Direct L-L phase-weighted TFM','incoherent':'Direct L-L incoherent DAS'}[getattr(u,'imaging_algorithm','tfm')]


if numba is not None:
    @numba.njit(nogil=True, parallel=True, cache=True, fastmath=True)
    def _tfm_linear(g, tx, rx, tau, accepted, fs, t0, n, out, coverage):
        # Specialized ARIM linear DAS path; negative fractional indices rejected.
        nt = g.shape[1]
        for point in numba.prange(tau.shape[0]):
            res_tmp = 0.0j
            count = 0
            for scan in range(g.shape[0]):
                i, j = tx[scan], rx[scan]
                if not accepted[point,i] or not accepted[point,j]: continue
                q = (tau[point,i] + tau[point,j] + t0)*fs
                if q < 0 or q >= nt-1: continue
                left = int(q)
                frac = q-left
                res_tmp += (1-frac)*g[scan,left] + frac*g[scan,left+1]
                count += 1 + (i != j)
            out[point] = res_tmp/(n*n)
            coverage[point] = count

    @numba.njit(nogil=True, parallel=True, cache=True)
    def _das(g, tx, rx, tau, accepted, fs, t0, n, method, interp, out, coverage):
        # Adapted from ARIM _delay_and_sum_noamp_linear: pixel-parallel,
        # element-wise lookup tables, interpolation and reduction in one loop.
        nt = g.shape[1]
        for p in numba.prange(tau.shape[0]):
            s = 0.0j
            energy = 0.0
            magnitude = 0.0
            phase = 0.0j
            count = 0
            nonzero = 0
            for k in range(g.shape[0]):
                i, j = tx[k], rx[k]
                if not accepted[p,i] or not accepted[p,j]: continue
                q = (tau[p,i] + tau[p,j] + t0)*fs
                if q < 0 or q > nt-1: continue
                if interp == 0:
                    if q >= nt-1: continue
                    left = int(q)
                    v = g[k,left] + (g[k,left+1]-g[k,left])*(q-left)
                else:
                    v = g[k,int(q+0.5)]
                count += 1 + (1 if method == 0 and i != j else 0)
                s += v
                if method != 0:
                    a = abs(v)
                    magnitude += a
                    energy += a*a
                    if a > 1e-12:
                        phase += v/a
                        nonzero += 1
            # Fixed full-aperture normalization; coverage is separate.
            if method == 1:
                factor = min(1.0, abs(s)**2/(count*energy)) if count and energy > 0 else 0.0
                s *= factor
            elif method == 2:
                factor = min(1.0, abs(phase)/nonzero) if nonzero else 0.0
                s *= factor
            elif method == 3:
                s = complex(magnitude,0.)
            out[p] = s/(n*n)
            coverage[p] = count


class NumbaTFM:
    def __init__(self,u,nt):
        backend, method, interpolation = validate_backend(u)
        if backend != 'numba': raise ValueError('Numba backend required')
        self.u=u; self.nt=nt; self.n=n=u.no_elements
        self.method={'tfm':0,'cf_tfm':1,'phase_tfm':2,'incoherent':3}[method]
        self.interp=int(interpolation=='nearest')
        self.x=np.linspace(u.x_offset-u.x_size/2,u.x_offset+u.x_size/2,int(np.ceil(u.x_size/u.pixel_size))+1)
        self.z=np.linspace(u.z_offset,u.z_offset+u.z_size,int(np.ceil(u.z_size/u.pixel_size))+1)
        X,Z=np.meshgrid(self.x,self.z); self.shape=X.shape
        pos=(np.arange(n)-(n-1)/2)*u.pitch
        dx=X.ravel()[:,None]-pos; zz=Z.ravel()[:,None]
        self.tau=np.ascontiguousarray(np.hypot(dx,zz)*1e-3/u.ph_velocity)
        self.accepted=np.ascontiguousarray(np.degrees(np.arctan2(abs(dx),zz))<=u.angle_limit) if u.angle_limit else np.ones(self.tau.shape,dtype=bool)
        if self.method==0: self.i,self.j=np.triu_indices(n)
        else: self.i,self.j=np.indices((n,n)).reshape(2,-1)
        self.off=self.i!=self.j
        self.bytes=self.tau.nbytes+self.accepted.nbytes
        self.timings={}
    def warmup(self):
        # Compile the exact dtype/signature before enabling the pulser.
        numba.set_num_threads(self.u.numba_threads)
        g=np.zeros((1,4),np.complex64); ix=np.zeros(1,np.int64)
        self._run(g,ix,ix,np.zeros((1,1)),np.ones((1,1),bool),1,np.zeros(1,np.complex64),np.zeros(1,np.int32))
    def _run(self,g,i,j,tau,accepted,n,out,cov):
        args=(g,i,j,tau,accepted,float(self.u.sample_freq),float(self.u.time_zero*1e-6),n)
        if self.method==0 and self.interp==0: _tfm_linear(*args,out,cov)
        else: _das(*args,self.method,self.interp,out,cov)
    def reconstruct_full(self,rf):
        u=self.u; n=self.n
        if rf.shape != (n,n,self.nt) or not np.isfinite(rf).all(): raise ValueError('Invalid FMC shape or values')
        numba.set_num_threads(u.numba_threads) # thread-local setting, including live worker
        start=time.perf_counter()
        g=rf[self.i,self.j].astype(np.float32)
        if self.method==0: g[self.off]+=rf[self.j[self.off],self.i[self.off]]
        g=preprocess_rf(g,u.sample_freq,u.pass_filter_range if u.filter_on else None,u.blank_us,u.taper_us)
        g=np.ascontiguousarray(hilbert(g,axis=-1),dtype=np.complex64)
        mid=time.perf_counter()
        out=np.zeros(self.tau.shape[0],np.complex64); cov=np.zeros(out.size,np.int32)
        self._run(g,self.i,self.j,self.tau,self.accepted,n,out,cov)
        self.timings={'rf_s':mid-start,'das_s':time.perf_counter()-mid}
        return self.x,self.z,out.reshape(self.shape),cov.reshape(self.shape)
    def reconstruct(self,rf):
        return self.reconstruct_full(rf)[:3]


def reconstruct_offline(u,rf,fs):
    from types import SimpleNamespace
    backend,_,_=validate_backend(u)
    if backend=='numpy':
        return fn_tfm(rf,fs,u.pitch,u.ph_velocity,u.time_zero,u.x_size,u.z_size,u.pixel_size,u.x_offset,u.z_offset,u.pass_filter_range if u.filter_on else None,u.angle_limit,u.blank_us,u.taper_us,u.chunk_pixels)
    v=SimpleNamespace(**vars(u)); v.no_elements=rf.shape[0]; v.sample_freq=fs
    engine=NumbaTFM(v,rf.shape[-1]); engine.warmup()
    result=engine.reconstruct_full(rf)
    print('Imaging stages:',engine.timings,flush=True)
    return result
