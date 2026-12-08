"""TPAC V1.7 live FMC/TFM. Place beside main_experiment.py.
No measurement files are written. Close the plot or press Ctrl+C to stop.
"""
from hardware_profile import EXPECTED_SERIAL, DEVICE_IP, DEVICE_PORT
from pathlib import Path
from types import SimpleNamespace
import queue
import subprocess
import tempfile
import threading
import time
import numpy as np

# %% 1. FMC ACQUISITION ---------------------------------------------------
compile_bridge = False      # automatically compile if DLL is missing
no_elements = 64
sample_freq = 50e6           # Hz
range_us = 50.0              # us
pulse_width_ns = 100.0       # ns
db_gain = 20.0
prf = 50.0                  # Hz; slot = 1e6 / prf (us)
warmup_matrices = 1
averages = 1                 # non-overlapping coherent averages per image
# Existing 100 V negative-pulse readback; hardware_profile.py governs limits.

# %% 2. TFM GEOMETRY ------------------------------------------------------
pitch = 0.3                  # mm
ph_velocity = 6418.0         # m/s, provisional calibration
time_zero = -0.30            # us
x_size, z_size = 30.0, 55.0   # mm
x_offset, z_offset = 0.0, 0.0 # mm
pixel_size = 0.5             # mm; finer grids reduce display rate

# %% 3. RF PROCESSING -----------------------------------------------------
filter_on = True
pass_filter_range = (2.5e6, 7.5e6)  # Hz
angle_limit = 0.0            # degrees; zero disables
blank_us = 1.5               # us
taper_us = 1.0               # us

# %% 4. LIVE DISPLAY ------------------------------------------------------
ascan_tx, ascan_rx = 1, 1    # one-based physical element numbers
db_range = 40.0
amplitude_reference = 'peak' # 'first' or 'peak' (each image)
ascan_ylim = None            # e.g. (-10, 10) ADC counts; None autoscale
max_session_s = 60.0         # bounded pilot; None only for supervised continuous use
empty_trace_ptp = 2          # weak trace warning threshold, ADC counts
max_bad_matrices = 3         # stop after this many consecutive all-zero-trace matrices
chunk_pixels = 128           # existing TFM working-memory parameter

# %% IMAGING ALGORITHM AND COMPUTATION
tfm_backend = 'numba'       # 'numpy' reference or 'numba' (ARIM-adapted)
imaging_algorithm = 'tfm'   # 'tfm', 'cf_tfm', 'phase_tfm', 'incoherent'
interpolation = 'linear'    # 'linear' or 'nearest' (Numba only)
numba_threads = 4           # leave CPU resources for acquisition



def offer_latest(q, item):
    """Single producer, single consumer: replace pending display work, not RF packets."""
    while True:
        try:
            q.put_nowait(item)
            return
        except queue.Full:
            try: q.get_nowait()
            except queue.Empty: pass


def capture_live(u, settings, profile, stop, frames, messages):
    from tpac import connect, require
    from fmc_config import build, verify
    from fmc_buffer import Matrix, decode
    from tpac_config_reference import number
    state = {}; cap = None; enum = None; attempted = False
    cleanup = True; failure = None
    n = settings.ELEMENT_COUNT
    def log(event, **kw): print(event, kw, flush=True)
    try:
        with tempfile.TemporaryDirectory(prefix='tpac_live_') as tmp:
            out = Path(tmp)
            n, points = build(settings, out/'requested.txt')
            hw, sw, g, enum, String = connect(profile.sdk, log, state)
            import clr
            clr.AddReference(str(Path(__file__).resolve().with_name('TpacFifoBridge.dll')))
            from TpacBridge import FmcCapture
            cap = FmcCapture(points, n, n)
            require(cap.Attach(hw.GetHWDevice()), 'Callback registration failed')
            attempted = True
            require(sw.SetConnectionState(enum.csConnected, False) and sw.IsConnected(), 'Connect failed')
            if sw.IsPulserEnabled():
                require(sw.EnablePulser(False), 'Disable failed')
                raise RuntimeError('Unexpected enabled pulser')
            ok, serial = g.GetSerialNumber(String.Empty)
            require(ok and bool(EXPECTED_SERIAL) and str(serial)==EXPECTED_SERIAL and int(g.GetFirmwareId())==0x2113 and int(g.GetElementCountMax())==64 and int(g.lGetClockFrequency())==100000000, 'Identity mismatch')
            custom = hw.GetCustomizedOEMPA()
            def export(name):
                f = out/name
                require(custom.ReadHWWriteFile(str(f)) and not sw.IsPulserEnabled(), 'Export failed or pulser enabled')
                return f
            export('before.txt')
            require(sw.SetLockDefaultDisablePulser(True) and sw.SetUnlockDefaultEnablePulser(False), 'Pulser policy failed')
            require(sw.GetLockDefaultDisablePulser() and not sw.GetUnlockDefaultEnablePulser() and not sw.IsPulserEnabled(), 'Pulser policy readback failed')
            require(custom.ReadFileWriteHW(str(out/'requested.txt')), 'Native FMC config upload failed')
            cfg = verify(export('after.txt'), settings)
            require(g.IsFullMatrixCapture() and int(g.GetCycleCount())==n and g.IsAscanEnabled() and str(g.GetAscanBitSize())=='cs8Bits' and str(g.GetTriggerMode())=='csOEMPAInternal' and str(g.GetAscanRequest())=='eAscanAll', 'FMC state mismatch')
            actual_prf = 1e6/number(cfg,'Cycle:0','TimeSlot')
            require(actual_prf <= profile.prf_hz[1]+1e-9, 'Readback PRF exceeds profile')
            require(cap.Attach(hw.GetHWDevice()), 'Callback re-registration failed')
            if stop.is_set(): return
            cap.Arm()
            require(sw.EnablePulser(True) and sw.IsPulserEnabled(), 'Enable failed')
            start = last = time.monotonic(); previous = None; initial_partial = False
            next_health = start + .25
            bad_matrices = 0
            print(f'Live capture: {actual_prf:g} Hz, {n} x {n}, {points} samples', flush=True)
            matrix = Matrix(n, points); complete = 0; accumulated = 0; total = None
            nominal = n/actual_prf
            while not stop.is_set():
                now = time.monotonic()
                if u.max_session_s is not None and now-start >= u.max_session_s: break
                require(now-last < max(5., 3*nominal), 'No complete FMC within watchdog interval')
                if now >= next_health:
                    counts = list(cap.Counts())
                    loss = [int(sw.GetStreamError()), int(sw.GetLostCountSocket()), int(sw.GetLostCountAscan())]
                    log('stream_health', received=counts[0], rejected=counts[1], dropped=counts[2], queued=counts[3], loss=loss, header=str(cap.LastHeader()))
                    require(not counts[1] and not counts[2], f'Rejected/dropped native callbacks: {counts}, header={cap.LastHeader()}')
                    require(not any(loss), f'Hardware stream loss: {loss}')
                    next_health = time.monotonic() + .25
                payload = cap.Drain(256)
                if not payload:
                    stop.wait(.001); continue
                for row in decode(str(payload), points):
                    if stop.is_set(): break
                    seq = int(row['sequence'])
                    if matrix.seq is not None and seq != matrix.seq:
                        require(previous is None and not initial_partial and seq==matrix.seq+1, 'Incomplete/discontinuous FMC')
                        initial_partial = True; matrix = Matrix(n,points)
                    if matrix.seq is None and previous is not None:
                        require(seq==previous+1, 'Duplicate/skipped FMC sequence')
                    matrix.add(row)
                    if not matrix.done: continue
                    now=time.monotonic(); interval=now-last; last=now
                    previous=matrix.seq; complete+=1
                    log('matrix_complete', sequence=previous, warmup=complete<=u.warmup_matrices, interval_s=round(interval,4))
                    rf=matrix.rf; matrix=Matrix(n,points)
                    if complete<=u.warmup_matrices: continue
                    ptp=rf.max(axis=-1).astype(np.int16)-rf.min(axis=-1).astype(np.int16)
                    weak = int(np.count_nonzero(ptp<=u.empty_trace_ptp))
                    zero = int(np.count_nonzero(np.all(rf==0,axis=-1)))
                    if weak: log('rf_quality', sequence=previous, weak_pairs=weak, zero_pairs=zero)
                    if zero:
                        bad_matrices += 1
                        total=None; accumulated=0
                        log('matrix_rejected', sequence=previous, reason='all-zero RF trace', consecutive=bad_matrices)
                        require(bad_matrices < u.max_bad_matrices, 'Repeated all-zero RF traces')
                        continue
                    bad_matrices=0
                    if total is None: total=rf.astype(np.float32)
                    else: total+=rf
                    accumulated+=1
                    if accumulated==u.averages:
                        total/=accumulated
                        offer_latest(frames,(previous,total,interval,now))
                        total=None; accumulated=0
            require(sw.EnablePulser(False) and not sw.IsPulserEnabled(), 'Disable verification failed')
            cap.Stop()
            counts=list(cap.Counts())
            loss = [int(sw.GetStreamError()), int(sw.GetLostCountSocket()), int(sw.GetLostCountAscan())]
            log('final_stream', counts=counts, loss=loss, header=str(cap.LastHeader()))
            require(not counts[1] and not counts[2] and not any(loss), 'Final stream loss')
    except Exception as exc:
        failure=repr(exc)
        if cap is not None:
            try:
                cap.Stop()
                log('failure_callback_state', counts=list(cap.Counts()), header=str(cap.LastHeader()))
            except Exception as diagnostic_exc:
                log('diagnostic_error', detail=repr(diagnostic_exc))
    finally:
        sw=state.get('sw'); hw=state.get('hw')
        if sw is not None and attempted:
            try:
                if sw.IsConnected(): require(sw.EnablePulser(False) and not sw.IsPulserEnabled(), 'Disable failed')
                else: raise RuntimeError('Connection lost; pulser state unverified')
            except Exception as exc: cleanup=False; log('cleanup_error', detail=repr(exc))
            try: require(sw.SetConnectionState(enum.csDisconnected,False), 'Disconnect failed')
            except Exception as exc: cleanup=False; log('cleanup_error',detail=repr(exc))
        if cap is not None:
            try: cap.Stop()
            except Exception as exc: cleanup=False; log('cleanup_error',detail=repr(exc))
        if hw is not None:
            try: hw.Dispose()
            except Exception as exc: cleanup=False; log('cleanup_error',detail=repr(exc))
        stop.set()
        messages.put(('capture',failure,cleanup))
        print('Capture ended. Cleanup:',cleanup,'Error:',failure,'Physically verify pulser off.',flush=True)


def imaging_live(u, stop, frames, results, messages, engine):
    try:
        from fn_tfm import preprocess_rf
        band=u.pass_filter_range if u.filter_on else None
        while not stop.is_set():
            try: seq,rf,interval,stamp=frames.get(timeout=.1)
            except queue.Empty: continue
            start=time.perf_counter()
            x,z,img=engine.reconstruct(rf)
            trace=preprocess_rf(rf[u.ascan_tx-1,u.ascan_rx-1],u.sample_freq,passband_hz=band,blank_us=u.blank_us,taper_us=u.taper_us)
            elapsed=time.perf_counter()-start
            print(f"TFM sequence {seq}: {elapsed:.3f} s",getattr(engine,'timings',{}),flush=True)
            offer_latest(results,(seq,x,z,np.abs(img),trace,interval,elapsed,stamp))
    except Exception as exc:
        messages.put(('imaging',repr(exc),None)); stop.set()


def main():
    from hardware_profile import PROFILE
    from experiment_validation import acquisition_settings, validate_imaging
    from fn_tfm import preprocess_rf  # ensure updated local module before hardware
    import matplotlib.pyplot as plt
    u=SimpleNamespace(**globals().copy()); u.mode='acquire'
    settings=acquisition_settings(u,PROFILE); validate_imaging(u,u.sample_freq)
    if any(type(v) is not int or not 1<=v<=u.no_elements for v in (u.ascan_tx,u.ascan_rx)): raise ValueError('A-scan elements out of range')
    if u.amplitude_reference not in ('first','peak'): raise ValueError('Invalid amplitude_reference')
    if u.max_session_s is not None and (not np.isfinite(u.max_session_s) or u.max_session_s<=0): raise ValueError('Invalid max_session_s')
    if u.ascan_ylim is not None and (len(u.ascan_ylim)!=2 or not np.isfinite(u.ascan_ylim).all() or u.ascan_ylim[0]>=u.ascan_ylim[1]): raise ValueError('Invalid ascan_ylim')
    root=Path(__file__).resolve().parent
    if u.compile_bridge or not (root/'TpacFifoBridge.dll').exists():
        subprocess.run(['powershell','-ExecutionPolicy','Bypass','-File',str(root/'build_bridge.ps1'),'-Sdk',PROFILE.sdk],check=True,cwd=root)
    from fn_tfm_live import CachedLiveTFM
    from fn_tfm_numba import NumbaTFM, validate_backend, image_title
    backend,_,_=validate_backend(u)
    if type(u.max_bad_matrices) is not int or u.max_bad_matrices < 1: raise ValueError('Invalid max_bad_matrices')
    start=time.perf_counter()
    engine=(NumbaTFM if backend=='numba' else CachedLiveTFM)(u,round(u.range_us*1e-6*u.sample_freq)+1)
    if backend=='numba': engine.warmup()
    print(f'Delay cache: {engine.bytes/1e6:.1f} MB, built in {time.perf_counter()-start:.3f} s',flush=True)
    stop=threading.Event(); frames=queue.Queue(maxsize=1); results=queue.Queue(maxsize=1); messages=queue.Queue()
    fig,(ax,im_ax)=plt.subplots(1,2,figsize=(11,6),gridspec_kw={'width_ratios':[1.5,1]},layout='constrained')
    t=np.arange(round(u.range_us*1e-6*u.sample_freq)+1)/u.sample_freq*1e6
    line,=ax.plot(t,np.zeros_like(t)); ax.set(xlabel='Time (us)',ylabel='ADC counts',title=f'Processed A-scan: Tx{u.ascan_tx} / Rx{u.ascan_rx}',xlim=(0,u.range_us)); ax.grid(True)
    if u.ascan_ylim is not None: ax.set_ylim(*u.ascan_ylim)
    x=np.linspace(u.x_offset-u.x_size/2,u.x_offset+u.x_size/2,int(np.ceil(u.x_size/u.pixel_size))+1)
    z=np.linspace(u.z_offset,u.z_offset+u.z_size,int(np.ceil(u.z_size/u.pixel_size))+1)
    im=im_ax.pcolormesh(x,z,np.full((len(z),len(x)),-u.db_range),shading='nearest',cmap='inferno',vmin=-u.db_range,vmax=0)
    im_ax.set(xlabel='Array-centred x (mm)',ylabel='Depth (mm)',title=image_title(u),xlim=(x[0],x[-1]),ylim=(z[-1],z[0])); im_ax.set_aspect('equal',adjustable='box')
    fig.colorbar(im,ax=im_ax,label='dB relative to '+('first image peak' if u.amplitude_reference=='first' else 'current image peak'),shrink=.9)
    status=fig.suptitle('Connecting / waiting for FMC...'); fig.canvas.mpl_connect('close_event',lambda event:stop.set())
    capture=threading.Thread(target=capture_live,args=(u,settings,PROFILE,stop,frames,messages),name='FMC')
    worker=threading.Thread(target=imaging_live,args=(u,stop,frames,results,messages,engine),name='TFM')
    reference=None; prev=None; skipped=0; shown=0
    plt.show(block=False)
    try:
        worker.start(); capture.start()
        while not stop.is_set() and plt.fignum_exists(fig.number):
            try:
                seq,x,z,amp,trace,interval,processing,stamp=results.get_nowait()
                peak=max(float(amp.max()),np.finfo(np.float32).tiny)
                if reference is None or u.amplitude_reference=='peak': reference=peak
                db=20*np.log10(np.maximum(amp/reference,10**(-u.db_range/20)))
                im.set_array(db.ravel()); line.set_ydata(trace)
                if u.ascan_ylim is None: ax.relim(); ax.autoscale_view(scalex=False,scaley=True)
                if prev is not None: skipped+=max(0,(seq-prev)//u.averages-1)
                prev=seq; shown+=1
                status.set_text(f'FMC {interval:.3f} s | TFM {processing:.3f} s | seq {seq} | display skips {skipped}')
                fig.canvas.draw_idle()
            except queue.Empty: pass
            plt.pause(.03)
    except KeyboardInterrupt: pass
    finally:
        stop.set()
        # Do not abandon a running SDK thread; native hangs require physical intervention.
        if capture.ident is not None: capture.join()
        if worker.ident is not None: worker.join()
    failed=False
    while not messages.empty():
        source,error,cleanup=messages.get_nowait()
        if error or cleanup is False: failed=True; print(source,error,'cleanup:',cleanup,flush=True)
    print(f'Displayed {shown} images; skipped {skipped} between displayed sequences. No measurement data saved.')
    if plt.fignum_exists(fig.number):
        status.set_text('Session ended — verify pulser off' if not failed else 'Session failed — verify pulser off')
        fig.canvas.draw_idle(); plt.show()
    if failed: raise RuntimeError('Live session failed; see console and physically verify pulser off')


if __name__=='__main__':
    main()
