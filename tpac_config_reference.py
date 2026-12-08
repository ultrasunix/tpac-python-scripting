"""TPAC V0.12: configuration-only test; never enables pulser.
Place next to sdk_loader.py from V0.10. No C# bridge required.
"""
import argparse
import configparser
from datetime import datetime
import faulthandler
import json
from pathlib import Path
from hardware_profile import EXPECTED_SERIAL, DEVICE_IP, DEVICE_PORT
from sdk_loader import load_sdk, DEFAULT_SDK

# Generic SDK voltage options (not confirmed for this Explorer):
# bipolar: +25..+100 V, -100..-25 V; unipolar: magnitude 25..400 V.
# fixed/unknown: do not issue voltage commands. V0.12 is configuration-only.
VOLTAGE_MODE = 'fixed'
CENTRE_FREQUENCY_MHZ = 5.0
SAMPLING_FREQUENCY_HZ = 50_000_000
RANGE_US = 30.0
PRF_HZ = 10.0


def parse_setup(path):
    raw = path.read_bytes()
    enc = 'utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else ('utf-16-le' if b'\x00' in raw[:100] else 'utf-8-sig')
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = str
    cfg.read_string(raw.decode(enc))
    return cfg


def number(cfg, section, key):
    value = cfg.get(section, key, fallback=None)
    return float(value.split()[0]) if value is not None else None


def summarize(cfg, clock):
    c = 'Cycle:0'; tx = c+'\\Pulser'; rx = c+'\\Receiver'
    r = number(cfg,c,'Range'); f = number(cfg,c,'PointFactor'); n = number(cfg,c,'PointCount')
    mode = cfg.get(c,'CompressionType',fallback=None)
    return dict(cycles=cfg.getint('Root','CycleCount'), voltage_field=cfg.get('Root','NegativePulseVoltage',fallback=None),
                range_us=r, start_us=number(cfg,c,'Start'), compression=mode, point_factor=f, point_count=n,
                inferred_sample_hz=clock/f if mode == 'Decimation' and f and f>0 else None,
                width_us=number(cfg,tx,'Width'), slot_us=number(cfg,c,'TimeSlot'),
                tx=cfg.get(tx,'Element',fallback=None),rx=cfg.get(rx,'Element',fallback=None),
                tx_count=number(cfg,tx,'Element.count'),rx_count=number(cfg,rx,'Element.count'),
                rectification=cfg.get(c,'Rectification',fallback=None), gain_analog_db=number(cfg,c,'GainAnalog'),gain_digital_db=number(cfg,c,'GainDigital'))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sdk',default=DEFAULT_SDK)
    p.add_argument('--output',type=Path,default=Path('check_v12'))
    p.add_argument('--configure',action='store_true')
    p.add_argument('--outputs-safe',action='store_true',help='Confirm outputs protected and no probe connected for configuration-only test')
    a=p.parse_args()
    if a.configure and not a.outputs_safe: p.error('--configure requires --outputs-safe')
    out=a.output.resolve()
    if out.exists(): out=out.with_name(out.name+'_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    out.mkdir(parents=True,exist_ok=False)
    print('Output directory:',out,flush=True)
    def log(event, **kw):
        line=json.dumps(dict(event=event,**kw),default=str); print(line,flush=True)
        with (out/'diagnostics.jsonl').open('a',encoding='utf8') as f: f.write(line+'\n')
    def call(name, fn):
        log('before',method=name); result=fn(); log('after',method=name,result=str(result)); return result
    def require(value,name):
        if not value: raise RuntimeError(name)
    hw=sw=None; attempted=False; success=False; cleanup=True
    try:
        load_sdk(a.sdk)
        from System import String, UInt32
        from csDriverOEMPA import csHWDeviceOEMPA, csEnumHardware, csEnumConnectionState
        busy,pid=call('IsMultiProcessConnected',lambda:csHWDeviceOEMPA.IsMultiProcessConnected(DEVICE_IP,UInt32(0)))
        require(not busy,f'Close AOS client {pid}')
        hw=call('base constructor',lambda:csHWDeviceOEMPA(csEnumHardware.csOEMPAmini,False,True))
        sw=hw.GetSWDevice(); general=hw.GetSWDeviceOEMPA()
        require(str(sw.GetCommunication())=='csTCP','Expected TCP')
        require(call('SetAddress',lambda:general.SetAddress(f'{DEVICE_IP}:{DEVICE_PORT}')),'SetAddress failed')
        attempted=True
        require(call('Connect',lambda:sw.SetConnectionState(csEnumConnectionState.csConnected,False)),'Connect failed')
        require(sw.IsConnected(),'Not connected')
        if sw.IsPulserEnabled():
            require(sw.EnablePulser(False),'Disable pulser failed'); raise RuntimeError('Unexpected initial pulser state; disabled and aborted')
        fw=int(general.GetFirmwareId()); elements=int(general.GetElementCountMax())
        require(fw==0x2113 and elements==64,'Numeric identity mismatch')
        ok,serial=general.GetSerialNumber(String.Empty)
        require(ok and bool(EXPECTED_SERIAL) and str(serial)==EXPECTED_SERIAL,'Serial identity mismatch')
        clock=int(general.lGetClockFrequency()); require(clock==100_000_000,'Unexpected clock')
        log('identity',serial=str(serial),firmware=hex(fw),elements=elements,clock_hz=clock,pulser_enabled=False)
        custom=hw.GetCustomizedOEMPA(); require(custom is not None,'Customized API missing')
        def export(name):
            path=out/name
            require(call('ReadHWWriteFile '+name,lambda:custom.ReadHWWriteFile(str(path))),'Export failed')
            require(path.is_file() and path.stat().st_size>0,'Export missing')
            require(not sw.IsPulserEnabled(),'Pulser unexpectedly enabled after export')
            return summarize(parse_setup(path),clock)
        before=export('before.txt'); log('setup_before',**before)
        if a.configure:
            require(call('SetLockDefaultDisablePulser',lambda:sw.SetLockDefaultDisablePulser(True)),'Lock policy failed')
            require(call('SetUnlockDefaultEnablePulser',lambda:sw.SetUnlockDefaultEnablePulser(False)),'Unlock policy failed')
            require(sw.GetLockDefaultDisablePulser() and not sw.GetUnlockDefaultEnablePulser(),'Lock policy verification failed')
            # Existing V0.10 candidate, which intentionally contains no voltage field.
            setup=Path(__file__).resolve().with_name('single_channel_50mhz.txt')
            cfg=parse_setup(setup); target=summarize(cfg,clock)
            require(not any('voltage' in k.lower() or 'hv' in k.lower() for section in cfg.sections() for k in cfg[section]),'Unexpected explicit voltage field in candidate')
            def matches(s):
                return (s['cycles']==1 and s['compression']=='Decimation' and s['point_factor']==2 and s['inferred_sample_hz']==SAMPLING_FREQUENCY_HZ and s['range_us']==RANGE_US and s['start_us']==0 and s['width_us']==0.5/CENTRE_FREQUENCY_MHZ and s['slot_us']==1e6/PRF_HZ and s['tx']==s['rx']=='0' and s['tx_count']==s['rx_count']==1 and s['rectification']=='Signed' and s['gain_analog_db']==20 and s['gain_digital_db']==0 and (s['point_count'] is None or 1500<=s['point_count']<=1501))
            require(matches(target),'Candidate does not match requested settings')
            require(not sw.IsPulserEnabled(),'Pulser must be disabled')
            require(call('ReadFileWriteHW',lambda:custom.ReadFileWriteHW(str(setup))),'Upload failed')
            require(not sw.IsPulserEnabled(),'Pulser unexpectedly enabled after upload')
            # Always export immediately after upload, before optional low-level queries.
            after=export('after.txt'); log('setup_after',**after)
            verified=matches(after) and general.GetCycleCount()==1 and not general.IsFullMatrixCapture() and str(general.GetAscanBitSize())=='cs8Bits' and general.IsAscanEnabled() and str(general.GetTriggerMode())=='csOEMPAInternal'
            log('configuration_verification',matched=verified,voltage_field_before=before['voltage_field'],voltage_field_after=after['voltage_field'],note='Sample rate inferred from exported decimation factor; not verified from acquired RF metadata. No explicit voltage command issued; configuration upload may affect defaults.')
            require(verified,'Readback mismatch; inspect after.txt')
        success=True
    except Exception as exc:
        log('error',detail=repr(exc))
    finally:
        if sw is not None and attempted:
            try:
                if sw.IsConnected():
                    require(call('Disable pulser',lambda:sw.EnablePulser(False)),'Disable failed')
                    require(not sw.IsPulserEnabled(),'Pulser off verification failed')
            except Exception as exc: cleanup=False; log('cleanup_error',detail=repr(exc))
            try: require(call('Disconnect',lambda:sw.SetConnectionState(csEnumConnectionState.csDisconnected,False)),'Disconnect failed')
            except Exception as exc: cleanup=False; log('cleanup_error',detail=repr(exc))
        if hw is not None:
            try: call('Dispose',hw.Dispose)
            except Exception as exc: cleanup=False; log('cleanup_error',detail=repr(exc))
    log('finished',passed=success and cleanup,cleanup_ok=cleanup,active=False)
    return 0 if success and cleanup else 1

if __name__=='__main__':
    faulthandler.enable(all_threads=True)
    raise SystemExit(main())
