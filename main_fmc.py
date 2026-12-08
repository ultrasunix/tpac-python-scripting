"""Native FMC pilot; capture consecutive complete matrices, then disconnect before imaging."""
import argparse,json,time,faulthandler
from datetime import datetime
from pathlib import Path
import numpy as np
from scipy.io import savemat
from tpac import connect,require
from hardware_profile import EXPECTED_SERIAL, DEVICE_IP, DEVICE_PORT
from sdk_loader import DEFAULT_SDK
from fmc_config import build,verify
from fmc_buffer import Session,decode,quality
import fmc_settings as e

def main(argv=None, settings=None, output=None):
    e = settings if settings is not None else __import__("fmc_settings")
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--sdk',default=DEFAULT_SDK)
    m=p.add_mutually_exclusive_group(required=True);m.add_argument('--configure',action='store_true');m.add_argument('--active',action='store_true')
    p.add_argument('--probe-approved',action='store_true');p.add_argument('--approved-max-v',type=float,default=0);p.add_argument('--approved-prf-hz',type=float,default=0)
    p.add_argument('--mapping-verified',action='store_true',help='Confirm pilot Tx/Rx identity against V1.1 references before full aperture')
    p.add_argument('--tfm-pitch-mm',type=float,help='Run TFM after validated capture and disconnection');p.add_argument('--velocity',type=float,default=e.VELOCITY_M_S);p.add_argument('--time-zero-us',type=float,default=e.TIME_ZERO_US);p.add_argument('--pixel-mm',type=float,default=e.PIXEL_MM)
    p.add_argument("--upload",action="store_true",help="Upload and verify configuration before active capture")
    a=p.parse_args(argv); shot_rate=1e6/e.SLOT_US
    warm=e.WARMUP_MATRICES; repeats=e.FMC_REPEATS
    if type(warm)!=int or type(repeats)!=int or warm<0 or repeats<1 or e.EMPTY_TRACE_PTP_COUNTS<0:p.error("Invalid warmup/repeat/quality settings")
    if a.active and (not a.probe_approved or a.approved_max_v<100 or a.approved_prf_hz<shot_rate):p.error('Explicit probe voltage and pulse-rate compatibility required')
    if a.active and e.ELEMENT_COUNT>3 and not a.mapping_verified:p.error('Verify 3x3 pilot mapping against single-pair measurements first')
    if a.tfm_pitch_mm is not None and (not a.active or not a.mapping_verified or a.tfm_pitch_mm<=0):p.error('Integrated TFM requires active capture, verified mapping and positive measured pitch')
    out=Path(output or ('fmc_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))).resolve();out.mkdir();print('Output:',out,flush=True)
    def log(event,**kw):
        line=json.dumps(dict(event=event,**kw),default=str)
        if event=='matrix_quality': print(event, 'sequence',kw['sequence'],'empty',len(kw['empty_pairs']),'rail pairs',len(kw['rail_pairs']),flush=True)
        else: print(line,flush=True)
        with (out/'diagnostics.jsonl').open('a') as f:f.write(line+'\n')
    n,points=build(e,out/'requested.txt'); session=Session(n,points,warm+repeats);state={}; cap=None;enum=None; attempted=False;error=None;cleanup=True;elapsed=None
    try:
        hw,sw,g,enum,String=connect(a.sdk,log,state)
        import clr
        clr.AddReference(str(Path(__file__).resolve().with_name('TpacFifoBridge.dll')))
        from TpacBridge import FmcCapture
        cap=FmcCapture(points,n,n);require(cap.Attach(hw.GetHWDevice()),'Callback registration failed')
        attempted=True;require(sw.SetConnectionState(enum.csConnected,False) and sw.IsConnected(),'Connect failed')
        if sw.IsPulserEnabled():require(sw.EnablePulser(False),'Disable failed');raise RuntimeError('Unexpected enabled pulser')
        ok,serial=g.GetSerialNumber(String.Empty);require(ok and bool(EXPECTED_SERIAL) and str(serial)==EXPECTED_SERIAL and int(g.GetFirmwareId())==0x2113 and int(g.GetElementCountMax())==64 and int(g.lGetClockFrequency())==100000000,'Identity mismatch')
        custom=hw.GetCustomizedOEMPA()
        def export(name):
            f=out/name;require(custom.ReadHWWriteFile(str(f)) and not sw.IsPulserEnabled(),'Export failed or pulser enabled');return f
        before=export('before.txt');require(sw.SetLockDefaultDisablePulser(True) and sw.SetUnlockDefaultEnablePulser(False),'Pulser policy failed')
        require(sw.GetLockDefaultDisablePulser() and not sw.GetUnlockDefaultEnablePulser() and not sw.IsPulserEnabled(),'Pulser policy readback failed')
        if a.configure or a.upload:
            require(custom.ReadFileWriteHW(str(out/'requested.txt')),'Native FMC config upload failed');path=export('after.txt')
        else:path=before
        log('live_fmc_state', enabled=bool(g.IsFullMatrixCapture()), hardware_cycles=int(g.GetCycleCount()), expected_cycles=n)
        cfg=verify(path,e)
        require(g.IsFullMatrixCapture() and int(g.GetCycleCount())==n and g.IsAscanEnabled() and str(g.GetAscanBitSize())=='cs8Bits' and str(g.GetTriggerMode())=='csOEMPAInternal' and str(g.GetAscanRequest())=='eAscanAll','FMC state mismatch')
        from tpac_config_reference import number
        actual_slot=number(cfg,'Cycle:0','TimeSlot')
        actual_prf=1e6/actual_slot
        if a.active: require(actual_prf<=a.approved_prf_hz+1e-9,'Readback PRF exceeds approved rate')
        log('configuration_verified',tx=n,rx=n,slot_us=actual_slot,requested_prf_hz=shot_rate,nominal_readback_prf_hz=actual_prf,points=points,voltage_written=False)
        require(cap.Attach(hw.GetHWDevice()),'Callback re-registration failed')
        if a.active:
            cap.Arm();start=time.perf_counter();require(sw.EnablePulser(True) and sw.IsPulserEnabled(),'Enable failed')
            deadline=start+max(5, (warm+repeats+2)*n*e.SLOT_US/1e6+3)
            while time.perf_counter()<deadline and not session.done:
                payload=cap.Drain(256)
                if not payload:time.sleep(.001);continue
                for row in decode(str(payload),points):
                    session.add(row,time.perf_counter()-start)
                    if session.done:break
            elapsed=time.perf_counter()-start
            require(sw.EnablePulser(False) and not sw.IsPulserEnabled(),'Disable verification failed');cap.Stop()
            counts=list(cap.Counts());loss=[int(sw.GetStreamError()),int(sw.GetLostCountSocket()),int(sw.GetLostCountAscan())]
            if len(session.completed_at)>1:
                interval=float(np.mean(np.diff(session.completed_at)))
                log('timing',mean_fmc_interval_s=interval,nominal_fmc_interval_s=n*actual_slot/1e6,observed_equivalent_shot_hz=n/interval,first_matrix_s=session.completed_at[0])
            log('capture',matrices=len(session.complete),seconds=elapsed,counts=counts,loss=loss,last_header=cap.LastHeader(),discarded_initial=len(session.partial))
            require(session.done and counts[1]==0 and counts[2]==0 and not any(loss),'Incomplete matrix / rejected callback / stream loss')
    except (Exception,KeyboardInterrupt) as ex:error=repr(ex);log('error',detail=error)
    finally:
        sw=state.get('sw');hw=state.get('hw')
        if sw is not None and attempted:
            try:
                if sw.IsConnected():require(sw.EnablePulser(False) and not sw.IsPulserEnabled(),'Disable failed')
            except Exception as ex:cleanup=False;log('cleanup_error',detail=repr(ex))
            try:require(sw.SetConnectionState(enum.csDisconnected,False),'Disconnect failed')
            except Exception as ex:cleanup=False;log('cleanup_error',detail=repr(ex))
        if cap is not None:cap.Stop()
        if hw is not None:
            try:hw.Dispose()
            except Exception as ex:cleanup=False;log('cleanup_error',detail=repr(ex))
    # Analyse and save only after hardware cleanup. Warm-up is excluded from imaging.
    good=True
    for k,matrix in enumerate(session.complete):
        q=quality(matrix.rf,e.EMPTY_TRACE_PTP_COUNTS)
        log('matrix_quality',index=k,sequence=matrix.seq,warmup=k<warm,completion_s=session.completed_at[k],empty_pairs=np.argwhere(q['empty']).tolist(),rail_pairs=np.argwhere(q['rail_counts']>0).tolist(),rail_counts=q['rail_counts'].tolist(),peak=q['peak'].tolist(),ptp=q['ptp'].tolist())
        if k>=warm and q['empty'].any():good=False
    passed=cleanup and error is None and (not a.active or (session.done and good))
    common=dict(time_s=np.arange(points)/e.SAMPLE_HZ,sample_hz=e.SAMPLE_HZ,tx_elements=np.arange(1,n+1),rx_elements=np.arange(1,n+1),mapping_verified=a.mapping_verified)
    if session.complete:
        all_rf=np.stack([m.rf for m in session.complete]); all_meta=[m.meta for m in session.complete]
        np.savez(out/'session.npz',rf=all_rf,sequences=np.array([m.seq for m in session.complete],dtype=np.uint64),completion_s=np.array(session.completed_at),warmup_count=warm,**common)
        (out/'session_frames.json').write_text(json.dumps(all_meta,indent=2))
        if warm:np.savez(out/'warmup.npz',rf=all_rf[:warm],**common)
        if len(session.complete)>warm:
            kept=all_rf[warm:];matrix=session.complete[warm]
            # Backward-compatible rf is the first measurement, never a warm-up.
            data=dict(rf=matrix.rf,rf_repeats=kept,rf_average=kept.mean(axis=0,dtype=np.float32),valid=matrix.valid,passed=passed,elapsed_s=elapsed,**common)
            if len(kept)>1:
                diff=kept[1:].astype(np.float32)-kept[0].astype(np.float32)
                log('repeatability',rms_difference_counts=float(np.sqrt(np.mean(diff**2))))
            np.savez(out/'fmc.npz',**data);savemat(out/'fmc.mat',data);(out/'frames.json').write_text(json.dumps(matrix.meta,indent=2))
    partials=session.partial+([session.current] if session.current.meta else [])
    for k,matrix in enumerate(partials):
        np.savez(out/f'partial_{k}.npz',rf=matrix.rf,valid=matrix.valid,**common)
        (out/f'partial_{k}_frames.json').write_text(json.dumps(matrix.meta,indent=2))
    log('finished',passed=passed,cleanup_ok=cleanup,active=a.active,matrices=len(session.complete),measurement_matrices=max(0,len(session.complete)-warm),pairs=len(session.complete)*n*n,note='Rail hits are warnings; near-empty measurement traces fail. Verify pulser off physically; native calls not bounded. Mapping requires reference verification.')
    if passed and a.active and a.tfm_pitch_mm is not None:
        import subprocess,sys
        return subprocess.call([sys.executable,str(Path(__file__).with_name('tfm.py')),str(out/'fmc.npz'),'--pitch-mm',str(a.tfm_pitch_mm),'--velocity',str(a.velocity),'--time-zero-us',str(a.time_zero_us),'--pixel-mm',str(a.pixel_mm),'--depth-mm',str(e.DEPTH_MM)])
    return 0 if passed else 1
if __name__=='__main__':faulthandler.enable();raise SystemExit(main())
