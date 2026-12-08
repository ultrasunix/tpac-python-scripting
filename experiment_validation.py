"""Validate user inputs without silently changing experimental conditions."""
import math
from types import SimpleNamespace
from hardware_profile import PROFILE


def bounded(name, value, limits, unit=''):
    lo, hi = limits
    if not all(math.isfinite(x) for x in (value,lo,hi)) or lo > hi or not lo <= value <= hi:
        raise ValueError(f'{name}={value} {unit}; permitted profile range [{lo}, {hi}] {unit}. No hardware operation performed.')
    return value


def integer(name, value, minimum):
    if type(value) is not int or value < minimum:
        raise ValueError(f'{name} must be an integer >= {minimum}')
    return value


def acquisition_settings(user, profile=PROFILE):
    n=integer('no_elements',user.no_elements,3)
    bounded('no_elements',n,profile.elements)
    if n>64: raise ValueError('Native interface supports at most 64 elements')
    prf=bounded('prf',user.prf,profile.prf_hz,'Hz')
    if prf<=0: raise ValueError('PRF must be positive')
    fs=user.sample_freq
    if not math.isfinite(fs) or fs<=0 or fs not in profile.sample_rates_hz:
        raise ValueError(f'sample_freq={fs}; supported profile values {profile.sample_rates_hz} Hz')
    factor=100e6/fs
    if factor<1 or abs(factor-round(factor))>1e-9: raise ValueError('Sample frequency must be an integer decimation of 100 MHz')
    duration=bounded('range_us',user.range_us,profile.range_us,'us')
    gain=bounded('db_gain',user.db_gain,profile.gain_db,'dB')
    width=bounded('pulse_width_ns',user.pulse_width_ns,profile.pulse_width_ns,'ns')
    slot=1e6/prf
    intervals=duration*1e-6*fs
    if duration<=0 or width<=0 or slot<=duration or intervals<1 or abs(intervals-round(intervals))>1e-6:
        raise ValueError('Invalid acquisition range, pulse width, time slot or fractional sample count')
    if profile.voltage_v!=100 or profile.sample_bits!=8:
        raise ValueError('Current backend supports only the existing 100 V readback and signed 8-bit RF; voltage writes unavailable')
    warm=integer('warmup_matrices',user.warmup_matrices,0)
    reps=integer('averages',user.averages,1)
    quality=integer('empty_trace_ptp',user.empty_trace_ptp,0)
    if quality>255: raise ValueError('Empty-trace threshold exceeds signed 8-bit peak-to-peak range')
    if user.mode=='acquire' and not (profile.operating_envelope_confirmed and profile.physical_mapping_confirmed):
        raise ValueError('Complete the one-time hardware_profile.py confirmation before active capture. Configuration/offline modes remain available.')
    return SimpleNamespace(ELEMENT_COUNT=n,SLOT_US=slot,RANGE_US=duration,SAMPLE_HZ=fs,GAIN_DB=gain,PULSE_WIDTH_NS=width,REPORTED_VOLTAGE_V=profile.voltage_v,WARMUP_MATRICES=warm,FMC_REPEATS=reps,EMPTY_TRACE_PTP_COUNTS=quality,VELOCITY_M_S=user.ph_velocity,TIME_ZERO_US=user.time_zero,PIXEL_MM=user.pixel_size,DEPTH_MM=user.z_size)


def validate_imaging(user, fs=None):
    for name in ('pitch','ph_velocity','x_size','z_size','pixel_size','db_range'):
        v=getattr(user,name)
        if not math.isfinite(v) or v<=0: raise ValueError(f'{name} must be finite and positive')
    for name in ('time_zero','x_offset','z_offset','blank_us','taper_us','angle_limit'):
        if not math.isfinite(getattr(user,name)): raise ValueError(f'{name} must be finite')
    if min(user.z_offset,user.blank_us,user.taper_us)<0 or not 0<=user.angle_limit<=90:
        raise ValueError('Depth offset, blank and taper must be nonnegative; angle must be 0–90 degrees')
    integer('chunk_pixels',user.chunk_pixels,1)
    if user.filter_on:
        lo,hi=user.pass_filter_range
        if not (math.isfinite(lo) and math.isfinite(hi) and 0<lo<hi and (fs is None or hi<fs/2)):
            raise ValueError('Bandpass must be positive, ordered and below Nyquist')
