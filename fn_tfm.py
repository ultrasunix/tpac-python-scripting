"""Direct L-L TFM, bounded working memory, symmetric Tx/Rx sum."""
import numpy as np
from scipy.signal import hilbert, butter, sosfiltfilt


def preprocess_rf(rf, fs, passband_hz=None, blank_us=5.0, taper_us=1.0):
    # Work on a copy to preserve original RF data
    g = np.array(rf, dtype=np.float32, copy=True)
    nt = g.shape[-1]
    t = np.arange(nt) / fs * 1e6
    # 1. Remove DC offset using the median of the later part of the A-scan
    baseline = np.median(g[..., nt//2:], axis=-1, keepdims=True)
    g -= baseline
    # 2. Suppress initial excitation transient
    if blank_us > 0:
        g[..., t < blank_us] = 0.0
        # Smooth transition after blanking
        if taper_us > 0:
            m = ((t >= blank_us) & (t < blank_us + taper_us))
            g[..., m] *= (0.5 - 0.5 * np.cos(np.pi * (t[m] - blank_us) / taper_us))
    # 3. Zero-phase bandpass filtering
    if passband_hz is not None:
        lo, hi = passband_hz
        if not 0 < lo < hi < fs / 2:
            raise ValueError('Passband must lie within Nyquist')
        sos = butter(4, [lo, hi],btype='bandpass',fs=fs,output='sos')
        g = sosfiltfilt(sos, g, axis=-1).astype(np.float32)
    return g


def fn_tfm(rf, fs, pitch_mm, velocity, time_zero_us, x_size, z_size,
           pixel_size, x_offset=0., z_offset=0., passband_hz=None,
           angle_limit_deg=0., blank_us=0., taper_us=1., chunk_pixels=128):
    # Geometry in mm; time zero is added to geometric TOF.
    a=np.asarray(rf); n=a.shape[0]; nt=a.shape[-1]
    if a.ndim!=3 or a.shape[1]!=n or not np.isfinite(a).all(): raise ValueError('Expected finite [tx,rx,time] FMC')
    if min(fs,pitch_mm,velocity,x_size,z_size,pixel_size)<=0 or z_offset<0 or not 0<=angle_limit_deg<=90 or chunk_pixels<1: raise ValueError('Invalid imaging parameters')
    x=np.linspace(x_offset-x_size/2,x_offset+x_size/2,int(np.ceil(x_size/pixel_size))+1)
    z=np.linspace(z_offset,z_offset+z_size,int(np.ceil(z_size/pixel_size))+1)
    X,Z=np.meshgrid(x,z);
    pos=(np.arange(n)-(n-1)/2)*pitch_mm
    i,j=np.triu_indices(n); off=i!=j; pairs=len(i)
    g=a[i,j].astype(np.float32); g[off]+=a[j[off],i[off]]
    t=np.arange(nt)/fs*1e6
    g = preprocess_rf(g, fs, passband_hz=passband_hz, blank_us=blank_us, taper_us=taper_us)
    g = hilbert(g, axis=-1).astype(np.complex64)
    out=np.zeros(X.size,np.complex64); coverage=np.zeros(X.size,np.int32)
    rows=np.arange(pairs)[:,None]
    
    for k in range(0,X.size,chunk_pixels):
        sl=slice(k,min(k+chunk_pixels,X.size)); dx=X.ravel()[sl][None,:]-pos[:,None]; zz=Z.ravel()[sl][None,:]
        tau=np.hypot(dx,zz)*1e-3/velocity
        q=(tau[i]+tau[j]+time_zero_us*1e-6)*fs
        valid=(q>=0)&(q<nt-1)
        if angle_limit_deg:
            angles=np.degrees(np.arctan2(np.abs(dx),zz)); valid &= (angles[i]<=angle_limit_deg)&(angles[j]<=angle_limit_deg)
        idx=np.clip(np.floor(q).astype(np.int64),0,nt-2); w=(q-idx).astype(np.float32)
        v=g[rows,idx]; v+=(g[rows,idx+1]-v)*w; v[~valid]=0
        out[sl]=v.sum(axis=0)/n**2;coverage[sl]=(valid*(1+off[:,None])).sum(axis=0)
    return x,z,out.reshape(X.shape),coverage.reshape(X.shape)
