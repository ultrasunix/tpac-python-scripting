"""TPAC V1.7 | Edit the sections below, then run this file."""

from pathlib import Path
from types import SimpleNamespace
from fn_experiment import run_experiment

# %% 1. EXPERIMENT CONTROL -------------------------------------------------
mode = 'configure'          # 'configure', 'acquire', 'offline'
compile_bridge = False      # Automatically builds if DLL is missing
offline_file = Path('fmc.npz') # Used only in offline mode

# %% 2. FMC ACQUISITION ----------------------------------------------------
no_elements = 64            # Contiguous elements, starting at element 1
sample_freq = 50e6          # Hz
range_us = 50.0             # us
pulse_width_ns = 100.0      # ns
db_gain = 20.0              # dB, analog gain
prf = 100.0                 # Hz; hardware slot = 1e6 / prf (us)
warmup_matrices = 1         # Rejected startup matrices
averages = 2                # Coherent software averages
# Voltage: fixed existing 100 V negative-pulse readback; not programmable here.
# Instrument-specific operating bounds: hardware_profile.py (one-time setup).

# %% 3. TFM GEOMETRY AND MATERIAL -------------------------------------------
pitch = 0.3                 # mm, IMASONIC 15467-1001
ph_velocity = 6418.0        # m/s, provisional calibration
time_zero = -0.30           # us, added to geometric travel time
x_size = 30.0               # mm, total lateral width
z_size = 55.0               # mm, total depth extent
x_offset = 0.0              # mm, lateral centre relative to array
z_offset = 0.0              # mm, top of imaging region
pixel_size = 0.2            # mm, maximum grid spacing

# %% 4. RF PROCESSING AND IMAGE DISPLAY -------------------------------------
filter_on = True
pass_filter_range = (2.5e6, 7.5e6) # Hz, zero-phase Butterworth bandpass
angle_limit = 0.0           # degrees from normal on each leg; 0 disables
blank_us = 1.5              # us, imaging only; 0 retains shallow echoes
taper_us = 1.0              # us, taper after blanking
db_range = 40.0             # positive display dynamic range, dB
save_image = True           # Export TFM MAT file; raw FMC is always saved


# %% IMAGING ALGORITHM AND COMPUTATION
tfm_backend = 'numba'       # 'numpy' reference or 'numba' (ARIM-adapted)
imaging_algorithm = 'tfm'   # 'tfm', 'cf_tfm', 'phase_tfm', 'incoherent'
interpolation = 'linear'    # 'linear' or 'nearest' (Numba only)
numba_threads = 4           # leave CPU resources for acquisition

# %% 5. ADVANCED NUMERICAL SETTINGS -----------------------------------------
empty_trace_ptp = 2         # ADC counts; near-empty trace criterion
chunk_pixels = 128          # Working-memory tuning, not a pixel-size limit

# %% 6. EXECUTE EXPERIMENT -------------------------------------------------
if __name__ == '__main__':
    try:
        run_experiment(SimpleNamespace(**globals().copy()))
    except (ValueError, RuntimeError) as exc:
        raise SystemExit(f"ERROR: {exc}") from None
