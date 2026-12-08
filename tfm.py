"""Direct-contact longitudinal TFM; bounded-memory vectorized linear interpolation."""
import argparse,time
from pathlib import Path
import numpy as np
from scipy.signal import hilbert
from scipy.io import savemat

def reconstruct(rf,fs,tx_x,rx_x,x,z,c,t0=0,block=256):
    rf=np.asarray(rf,dtype=np.float32)
    if rf.ndim!=3 or rf.shape[:2]!=(len(tx_x),len(rx_x)) or rf.shape[-1]<2:raise ValueError('Invalid FMC shape')
    if fs<=0 or c<=0 or not np.isfinite(rf).all():raise ValueError('Invalid RF or velocity')
    analytic=hilbert(rf,axis=-1).astype(np.complex64,copy=False)
    traces=analytic.reshape(-1,rf.shape[-1]); pair=np.arange(len(traces))[:,None]
    X,Z=np.meshgrid(x,z); xx=X.ravel();zz=Z.ravel(); result=np.zeros(len(xx),np.complex64); coverage=np.zeros(len(xx),np.int32)
    # precompute one-way propagation times; avoid pair x entire image temporary.
    tx_t=np.hypot(np.asarray(tx_x)[:,None]-xx,zz)/c
    rx_t=np.hypot(np.asarray(rx_x)[:,None]-xx,zz)/c
    for i in range(0,len(xx),block):
        sl=slice(i,min(i+block,len(xx)))
        q=((tx_t[:,None,sl]+rx_t[None,:,sl]+t0)*fs).reshape(len(traces),-1)
        k=np.floor(q).astype(np.int32); mask=(k>=0)&(k<rf.shape[-1]-1)
        frac=(q-k).astype(np.float32); k=np.clip(k,0,rf.shape[-1]-2)
        v=traces[pair,k]*(1-frac)+traces[pair,k+1]*frac
        v[~mask]=0;result[sl]=v.sum(axis=0)/len(traces);coverage[sl]=mask.sum(axis=0)
    return result.reshape(X.shape),coverage.reshape(X.shape)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('file',type=Path);p.add_argument('--pitch-mm',type=float,required=True);p.add_argument('--velocity',type=float,default=6320);p.add_argument('--time-zero-us',type=float,default=0);p.add_argument('--pixel-mm',type=float,default=.5);p.add_argument('--depth-mm',type=float,default=50);p.add_argument('--floor',type=float,default=-40);p.add_argument('--x-margin-mm',type=float,default=5);p.add_argument('--preview-unverified-mapping',action='store_true');p.add_argument('--no-show',action='store_true');a=p.parse_args()
    if min(a.pitch_mm,a.pixel_mm,a.depth_mm,a.velocity)<=0 or a.floor>=0 or a.x_margin_mm<0:p.error('Invalid imaging geometry')
    with np.load(a.file,allow_pickle=False) as d:
        if not bool(d['passed']) or not d['valid'].all():p.error('Incomplete or failed acquisition; no TFM')
        if not bool(d['mapping_verified']) and not a.preview_unverified_mapping:p.error('Verify mapping first, or explicitly request unverified preview')
        rf=d['rf'];fs=float(d['sample_hz']);tx=d['tx_elements'];rx=d['rx_elements'];mapping=bool(d['mapping_verified'])
    center=(tx[0]+tx[-1])/2;tx_x=(tx-center)*a.pitch_mm/1000;rx_x=(rx-center)*a.pitch_mm/1000
    x=np.arange(tx_x.min()*1000-a.x_margin_mm,tx_x.max()*1000+a.x_margin_mm+a.pixel_mm/2,a.pixel_mm)/1000
    z=np.arange(0,a.depth_mm+a.pixel_mm/2,a.pixel_mm)/1000
    if len(x)*len(z)>250000:p.error('Grid too large; increase pixel spacing')
    start=time.perf_counter();img,coverage=reconstruct(rf,fs,tx_x,rx_x,x,z,a.velocity,a.time_zero_us*1e-6);elapsed=time.perf_counter()-start
    amp=abs(img); ref=max(float(amp.max()),np.finfo(np.float32).tiny);db=20*np.log10(np.maximum(amp/ref,10**(a.floor/20)))
    savemat(a.file.with_name('tfm.mat'),dict(image_complex=img,image_amplitude=amp,image_db=db,coverage=coverage,x_mm=x*1000,z_mm=z*1000,pitch_mm=a.pitch_mm,velocity_m_s=a.velocity,time_zero_us=a.time_zero_us,reconstruction_s=elapsed,mapping_verified=mapping))
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots();im=ax.imshow(db,extent=[x[0]*1000,x[-1]*1000,z[-1]*1000,z[0]*1000],aspect='equal',vmin=a.floor,vmax=0,cmap='inferno');ax.set(xlabel='x (mm), array-centred',ylabel='Depth (mm)',title='Direct L-L TFM'+(' — unverified mapping preview' if not mapping else ''));fig.colorbar(im,ax=ax,label='dB relative to image peak');fig.tight_layout();fig.savefig(a.file.with_name('tfm.png'),dpi=180);print(f'TFM reconstruction: {elapsed:.3f} s, {len(x)} x {len(z)} pixels; excludes file I/O and plotting')
    if not a.no_show:plt.show()
    else:plt.close(fig)
if __name__=='__main__':main()
