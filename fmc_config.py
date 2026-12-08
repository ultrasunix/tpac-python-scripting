from pathlib import Path
from tpac_config_reference import parse_setup, number
from tpac import require
import math
import re

def build(e,path):
    n=e.ELEMENT_COUNT
    require(type(n)==int and 3<=n<=64,'Use 3–64 contiguous elements starting at element 1')
    require(all(math.isfinite(v) for v in (e.SAMPLE_HZ,e.RANGE_US,e.GAIN_DB,e.PULSE_WIDTH_NS,e.SLOT_US)), 'Nonfinite acquisition parameter')
    require(e.SAMPLE_HZ>0 and e.RANGE_US>0 and e.PULSE_WIDTH_NS>0 and e.SLOT_US>e.RANGE_US, 'Invalid sample/range/pulse/slot')
    factor=100e6/e.SAMPLE_HZ
    require(factor>=1 and abs(factor-round(factor))<1e-9,'Sampling frequency must be an integer decimation of 100 MHz')
    intervals=e.RANGE_US*1e-6*e.SAMPLE_HZ
    require(abs(intervals-round(intervals))<1e-6 and intervals>=1,'Range must contain an integer number of sample intervals')
    require(e.REPORTED_VOLTAGE_V==100,'Only the existing reported 100 V configuration is verified; no voltage writes supported')
    cfg=parse_setup(Path(__file__).with_name('single_channel_50mhz.txt'))
    base={s:dict(cfg[s]) for s in cfg.sections() if s.startswith('Cycle:')}
    for s in base:cfg.remove_section(s)
    cfg['Root'].update(CycleCount=str(n),EnableFMC='1',FMCElementStart='0',FMCElementStop=str(n-1),FMCElementStep='1',EnableMatrixCallback='0',AscanBitSize='8Bits')
    for i in range(n):
        c=f'Cycle:{i}'
        for s,values in base.items():cfg[c+s[len('Cycle:0'):]]=values
        cfg[c].update(Range=f'{e.RANGE_US:.6f} us',TimeSlot=f'{e.SLOT_US:.6f} us',Maximum='1',PointFactor=str(round(factor)),GainAnalog=f'{e.GAIN_DB:.6f} dB')
        # As in the supplied AOS FMC example, Rx placeholder is expanded by native FMC config loader.
        for suffix in ('\\Pulser','\\Receiver'):cfg[c+suffix]['Element']=str(i)
        cfg[c+'\\Pulser']['Width']=f'{e.PULSE_WIDTH_NS/1000:.6f} us'
    with path.open('w',encoding='ascii') as f:cfg.write(f,space_around_delimiters=False)
    return n,round(intervals)+1

def receiver_elements(cfg, section):
    """Decode plain or offset-indexed AOS element lists; reject ambiguity."""
    count = cfg.getint(section, 'Element.count')
    require(1 <= count <= 64, f'{section}: invalid element count {count}')
    keys = [k for k in cfg[section] if re.fullmatch(r'Element_\d+', k)]
    def decode(key):
        raw = cfg.get(section, key).strip()
        require(re.fullmatch(r'\d+(?:\s*;\s*\d+)*', raw) is not None,
                f'{section}: malformed {key}: {raw}')
        return [int(v.strip()) for v in raw.split(';')]
    if cfg.has_option(section, 'Element'):
        require(not keys, f'{section}: ambiguous plain and indexed element lists')
        result = decode('Element')
    else:
        require(bool(keys), f'{section}: no element list found')
        result = []
        for key in sorted(keys, key=lambda k: int(k.split('_')[1])):
            offset = int(key.split('_')[1])
            require(offset == len(result), f'{section}: invalid block offset {key}; expected {len(result)}')
            result.extend(decode(key))
    require(len(result) == count, f'{section}: expected {count} entries, got {len(result)}')
    require(len(set(result)) == count and all(0 <= x < 64 for x in result),
            f'{section}: duplicate or out-of-range elements')
    return result

def verify(path,e):
    c=parse_setup(path); n=e.ELEMENT_COUNT
    require(c.getint('Root','EnableFMC',fallback=0)==1,'FMC not enabled in export')
    exported=c.getint('Root','CycleCount')
    if exported==1:
        sweep=tuple(c.getint('Root',k,fallback=-1) for k in ('FMCPulserStart','FMCPulserStop','FMCPulserStep'))
        require(sweep==(0,n-1,1),f'Compact FMC sweep mismatch: {sweep}; expected (0,{n-1},1). Use 3-element pilot if 2-element stop is -1.')
        indices=[0]
    else:
        require(exported==n,f'Exported cycle count {exported}, expected {n}')
        indices=range(n)
    require(number(c,'Root','NegativePulseVoltage')==100,'Voltage field mismatch')
    # PAmini may omit FMCElementStart/Stop on export; inspect actual Rx aperture.
    for i in indices:
        s=f'Cycle:{i}'; p=s+'\\Pulser'; r=s+'\\Receiver'
        for k,v in {'Start':0,'Range':getattr(e,'RANGE_US',50),'PointFactor':100e6/getattr(e,'SAMPLE_HZ',50e6),'GainAnalog':e.GAIN_DB,'GainDigital':0,'FilterIndex':1,'GateCount':0}.items():require(number(c,s,k)==v,f'{s} {k} mismatch')
        require(abs(number(c,s,'TimeSlot')-e.SLOT_US)<1.0,f'{s} timing mismatch')
        require(c.get(s,'CompressionType')=='Decimation' and c.get(s,'Rectification')=='Signed' and c.get(s,'Maximum',fallback='1')=='1','RF mode mismatch')
        for k,v in {'Element.count':1,'Element':i,'Width':getattr(e,'PULSE_WIDTH_NS',100)/1000,'Delay':0,'WedgeDelay':0,'CenterDelay':0}.items():require(number(c,p,k)==v,f'{p} {k} mismatch')
        rx=receiver_elements(c,r)
        require(c.getint(r,'Element.count')==n and rx==list(range(n)),f'{r} individual receiving aperture not verified: {rx}')
    return c
