"""Verified V0.12 connection and configuration baseline."""
from hardware_profile import EXPECTED_SERIAL, DEVICE_IP, DEVICE_PORT
from sdk_loader import load_sdk
from tpac_config_reference import parse_setup, summarize

def require(value, message):
    if not value: raise RuntimeError(message)

def connect(sdk, log, state):
    require(bool(EXPECTED_SERIAL), "Set EXPECTED_SERIAL in hardware_local.py before connecting")
    load_sdk(sdk)
    from System import String, UInt32
    from csDriverOEMPA import csHWDeviceOEMPA, csEnumHardware, csEnumConnectionState
    busy,pid=csHWDeviceOEMPA.IsMultiProcessConnected(DEVICE_IP,UInt32(0))
    require(not busy, f'Close AOS client {pid}')
    hw=csHWDeviceOEMPA(csEnumHardware.csOEMPAmini,False,True); state['hw']=hw
    sw=hw.GetSWDevice(); state['sw']=sw
    g=hw.GetSWDeviceOEMPA()
    require(str(sw.GetCommunication())=='csTCP','TCP required')
    require(g.SetAddress(f'{DEVICE_IP}:{DEVICE_PORT}'),'SetAddress failed')
    return hw,sw,g,csEnumConnectionState,String

def verify(hw,sw,g,String,out,log, target=None, name="before.txt"):
    require(sw.IsConnected(),'Not connected')
    if sw.IsPulserEnabled():
        require(sw.EnablePulser(False),'Cannot disable unexpected pulser'); raise RuntimeError('Unexpected enabled pulser; aborted')
    ok,serial=g.GetSerialNumber(String.Empty)
    require(ok and bool(EXPECTED_SERIAL) and str(serial)==EXPECTED_SERIAL and int(g.GetFirmwareId())==0x2113 and int(g.GetElementCountMax())==64,'Identity mismatch')
    clock=int(g.lGetClockFrequency()); require(clock==100000000,'Unexpected clock')
    require(g.GetCycleCount()==1 and not g.IsFullMatrixCapture() and str(g.GetAscanBitSize())=='cs8Bits' and g.IsAscanEnabled() and str(g.GetTriggerMode())=='csOEMPAInternal' and str(g.GetAscanRequest())=='eAscanAll','Acquisition state mismatch')
    path=out/name; require(hw.GetCustomizedOEMPA().ReadHWWriteFile(str(path)),'Export failed')
    cfg=parse_setup(path); s=summarize(cfg,clock)
    log('configuration',**s)
    if target is not None:
        require(all(s[k]==v for k,v in target.items()),'Configuration differs from requested settings')
    require(cfg.get("Cycle:0","Maximum",fallback="1")=="1","Maximum buffer disabled")
    require(cfg.get('Cycle:0','FilterIndex')=='1','Filter index changed')
    require(not sw.IsPulserEnabled(),'Pulser on after export')
    return s
