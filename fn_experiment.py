"""Reusable experiment orchestration. Routine settings live in main_experiment.py."""
from pathlib import Path
from datetime import datetime
import subprocess, time
import numpy as np
from scipy.io import savemat
from hardware_profile import PROFILE
from experiment_validation import acquisition_settings, validate_imaging

def run_experiment(user, profile=PROFILE):
    # Named settings are local to this execution.
    mode=user.mode
    compile_bridge=user.compile_bridge
    no_elements=user.no_elements
    prf=user.prf
    offline_file=user.offline_file
    pitch=user.pitch
    ph_velocity=user.ph_velocity
    time_zero=user.time_zero
    x_size=user.x_size
    z_size=user.z_size
    x_offset=user.x_offset
    z_offset=user.z_offset
    pixel_size=user.pixel_size
    db_range=user.db_range
    filter_on=user.filter_on
    pass_filter_range=user.pass_filter_range
    angle_limit=user.angle_limit
    blank_us=user.blank_us
    taper_us=user.taper_us
    chunk_pixels=user.chunk_pixels
    save_image=user.save_image
    sdk=profile.sdk
    root=Path(__file__).resolve().parent

    if mode not in ('configure','acquire','offline'): raise ValueError('Invalid mode')

    if mode!='configure':
        validate_imaging(user, user.sample_freq if mode=='acquire' else None)
        from fn_tfm_numba import validate_backend
        validate_backend(user)

    if mode!='offline':
        settings=acquisition_settings(user,profile)
        from main_fmc import main as capture
        if compile_bridge or not (root/'TpacFifoBridge.dll').exists():
            subprocess.run(['powershell','-ExecutionPolicy','Bypass','-File',str(root/'build_bridge.ps1'),'-Sdk',sdk],check=True,cwd=root)
        out=root/('experiment_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        args=['--sdk',sdk,'--configure' if mode=='configure' else '--active']
        if mode=='acquire': args+=['--upload','--probe-approved','--mapping-verified','--approved-max-v',str(profile.voltage_v),'--approved-prf-hz',str(profile.prf_hz[1])]
        print(f'Expected fixed negative-pulse voltage readback: {profile.voltage_v:g} V (no voltage write)')
        print(f'Raw RF session size: {(settings.WARMUP_MATRICES+settings.FMC_REPEATS)*no_elements**2*(round(settings.RANGE_US*1e-6*settings.SAMPLE_HZ)+1)/1e6:.2f} MB before processing copies')
        print(f'Requested PRF {prf:g} Hz, slot {settings.SLOT_US:g} us; nominal FMC {no_elements/prf:.4f} s')
        if capture(args,settings,out)!=0: raise RuntimeError('Hardware operation failed; check diagnostics and physically verify pulser off')
        if mode=='configure': return
        source=out/'fmc.npz'
    else: source=offline_file;out=source.resolve().parent
    # %% 4. Load acquired FMC and reconstruct after disconnection
    from fn_tfm import preprocess_rf
    from fn_tfm_numba import reconstruct_offline, image_title
    import matplotlib.pyplot as plt
    with np.load(source,allow_pickle=False) as d:
        if 'passed' in d and not bool(d['passed']): raise ValueError('Capture failed validation')
        if 'mapping_verified' not in d or not bool(d['mapping_verified']): raise ValueError('Unverified physical mapping')
        rf=d['rf_average'] if 'rf_average' in d else d['rf'];fs=float(d['sample_hz']);t=d['time_s']
    validate_imaging(user,fs)
    if not np.allclose(t,np.arange(rf.shape[-1])/fs,rtol=1e-7,atol=1e-12): raise ValueError('Only zero-start uniformly sampled RF supported')
    start=time.perf_counter()
    x,z,img,coverage=reconstruct_offline(user,rf,fs)
    print(f'TFM reconstruction: {time.perf_counter()-start:.3f} s')
    amp=np.abs(img); ref=max(float(amp.max()),np.finfo(np.float32).tiny);db=20*np.log10(np.maximum(amp/ref,10**(-db_range/20)))
    if save_image: savemat(out/('tfm_script_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.mat'),dict(x_mm=x,z_mm=z,image=img,image_db=db,coverage=coverage,velocity_m_s=ph_velocity,pitch_mm=pitch,time_zero_us=time_zero,passband_hz=np.array(pass_filter_range if filter_on else []),angle_limit_deg=angle_limit,blank_us=blank_us,taper_us=taper_us,display_range_db=db_range,imaging_algorithm=getattr(user,'imaging_algorithm','tfm'),tfm_backend=getattr(user,'tfm_backend','numba'),interpolation=getattr(user,'interpolation','linear')))
    
    # %% A-scan plotting
    raw_ascan = rf[0, 0]
    processed_ascan = preprocess_rf(
        raw_ascan,
        fs,
        passband_hz=(pass_filter_range if filter_on else None),blank_us=blank_us,taper_us=taper_us)
    fig, axes = plt.subplots(2, 1,figsize=(8, 6),sharex=True,layout='constrained')
    # Original RF signal
    axes[0].plot(t * 1e6, raw_ascan)
    axes[0].set_title('Raw A-scan: Tx1 / Rx1')
    axes[0].set_ylabel('ADC counts')
    axes[0].grid(True)
    # Processed RF signal
    axes[1].plot(t * 1e6, processed_ascan)
    axes[1].set_title('Processed A-scan: Tx1 / Rx1')
    axes[1].set_xlabel('Time (us)')
    axes[1].set_ylabel('ADC counts')
    axes[1].grid(True)
   
    if save_image: fig.savefig(out/'ascan_comparison.png',dpi=300,bbox_inches='tight')
    # %% TFM image plotting
    from mpl_toolkits.axes_grid1 import make_axes_locatable
    fig, ax = plt.subplots(figsize=(5.5, 7.5))
    im = ax.pcolormesh(x, z, db, shading='nearest',cmap='inferno',vmin=-db_range,vmax=0)
    ax.invert_yaxis()
    ax.set_aspect('equal', adjustable='box')
    ax.set_title(image_title(user))
    ax.set_xlabel('Array-centred x (mm)')
    ax.set_ylabel('Depth (mm)')
    ax.set_xlim(x[0], x[-1])
    cax = make_axes_locatable(ax).append_axes('right',size='5%',pad=0.15)
    fig.colorbar(im,cax=cax,label='dB relative to image peak')
    fig.tight_layout()
    if save_image: fig.savefig(out/'tfm_image.png',dpi=300,bbox_inches='tight')
    plt.show()

