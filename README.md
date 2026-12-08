# TPAC Python Scripting v1.7

Python-based full matrix capture (FMC) and ultrasonic imaging for the TPAC Explorer 64/64. Designed for script-driven experiments and continuous inspection, with a Numba-accelerated, ARIM-adapted imaging backend.

**Research software.** Not a manufacturer-supported or certified inspection system. Confirm probe compatibility, physical channel mapping and the operating envelope before enabling transmission.

## Features

- Native FMC: one transmitting element per shot, parallel reception on the selected aperture.
- Conventional direct longitudinal-longitudinal (L-L) TFM, coherence-factor TFM, phase-weighted TFM and incoherent delay-and-sum.
- Shared RF baseline correction, blanking, tapering, optional bandpass filtering and analytic-signal reconstruction.
- Offline data processing, single acquisition with MAT/NPZ export, and bounded-memory live display without measurement storage.
- Element-based travel-time tables and multicore Numba beamforming; NumPy reference retained.

## Quick start (Windows x64)

See [the setup and operating manual](docs/TPAC_v1.7_User_Guide.pdf) for the full procedure. The original experimental setup used Windows PowerShell, 64-bit Python 3.14, AOS OEMPA Kit64 1.3.0.2y and an Explorer 64/64 with firmware 0x2113 and 100 MHz clock. Other firmware/device variants are not validated.

1. Obtain the matching AOS SDK installer from TPAC; install it locally. Do not redistribute the vendor installer or DLLs. Connect the approved power supply, probe and dedicated Ethernet cable. Set the laptop Ethernet IPv4 to an unused address such as `192.168.1.100`, mask `255.255.255.0`, no gateway on that dedicated link. The example controller address is `192.168.1.11`, TCP port 5001; verify these with your equipment. Use Gigabit full duplex or auto-negotiation.
2. Verify connectivity with `ping 192.168.1.11`. Use the vendor OEMPATool with OEM-PAmini device type to establish a connection and verify identity with the pulser off. Close the vendor application before running Python.
3. In PowerShell, from the repository root, install dependencies in a virtual environment:

```powershell
python --version
python -c "import struct; print(struct.calcsize('P')*8)"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -c "import numpy, scipy, matplotlib, numba, pythonnet; print(numba.__version__)"
```

4. Create the local instrument configuration:

```powershell
Copy-Item hardware_local.example.py hardware_local.py
notepad hardware_local.py
```

Set `EXPECTED_SERIAL` from the actual device, `DEVICE_IP`, `DEVICE_PORT` and, if necessary, `PROFILE_OVERRIDES['sdk']`. Default SDK directory: `C:\Program Files\AOS\OEMPA 1.3.0.2`. Both `csDriverOEMPA.dll` and `csDriverOEMPAmini.dll` must exist there. The two approval flags default to False; confirm the actual probe limits and physical channel mapping independently before setting them True. Do not use a software test as evidence of electrical safety.

5. Compile the local x64 C# bridge (.NET Framework v4 compiler):

```powershell
powershell -ExecutionPolicy Bypass -File .\build_bridge.ps1
```

If the SDK is installed elsewhere, append `-Sdk 'C:\your\SDK'`. The main scripts can also build the bridge automatically if absent. Run only trusted local scripts.

6. Run the no-hardware tests:

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_fmc test_fmc_export test_session test_script test_validation test_accelerated
```

Expected: 32 tests, OK. This does not validate hardware or cabling.

## Workflow

Edit the parameter blocks at the top of `main_experiment.py`, then run:

```powershell
.\.venv\Scripts\python.exe -u main_experiment.py
```

| Mode | Behaviour |
| --- | --- |
| `configure` | Upload and verify FMC settings with pulser off; no RF acquisition. Default on fresh download. |
| `acquire` | Capture validated FMC, disconnect, reconstruct and export. Requires confirmed local profile. |
| `offline` | Load a validated `fmc.npz` via `offline_file = Path(r'C:\data\fmc.npz')`; no hardware access. |

For live inspection, edit `main_exp_live.py` and run:

```powershell
.\.venv\Scripts\python.exe -X faulthandler -u main_exp_live.py
```

Start at 50 Hz PRF, one average, 0.5 mm pixels and 60 s session. Try 0.2 mm after checking stability; try 100 Hz only inside the independently confirmed operating envelope. Close the plot or press Ctrl+C to request shutdown. Always physically verify pulser off; native SDK calls can outlast Python timeouts. Live mode stores no measurement files, but may use temporary configuration files and compilation caches.

## Parameter reference

| Parameter | Example | Meaning |
| --- | --- | --- |
| `no_elements` | 64 | Contiguous aperture starting at element 1 |
| `sample_freq` | 50e6 | Sampling frequency (Hz), inferred from decimation |
| `range_us` | 50.0 | RF acquisition duration (microseconds) |
| `pulse_width_ns` | 100.0 | Pulse width (ns) |
| `db_gain` | 20.0 | Analogue gain (dB) |
| `prf` | 50 or 100 | Shot rate (Hz); time slot = 1e6/PRF in microseconds |
| `warmup_matrices`, `averages` | 1, 2 (offline acquisition) | Discard startup matrix; coherent RF averaging (live default 1) |
| `pitch` | 0.3 | Element pitch (mm) |
| `ph_velocity`, `time_zero` | 6418.0, -0.30 | Provisional aluminium calibration (m/s, microseconds) |
| `x_size`, `z_size` | 30.0, 55.0 | Region width and depth extent (mm) |
| `x_offset`, `z_offset` | 0.0, 0.0 | Lateral centre and top depth (mm) |
| `pixel_size` | 0.2 | Maximum grid spacing (mm); live default 0.5 |
| `filter_on`, `pass_filter_range` | True, (2.5e6, 7.5e6) | Zero-phase Butterworth bandpass (Hz) |
| `blank_us`, `taper_us` | 1.5, 1.0 | Early-time suppression and taper (microseconds) |
| `angle_limit` | 0.0 | Each-leg angular limit from normal (degrees); zero disables |
| `db_range` | 40.0 | Positive display dynamic range (dB) |
| `tfm_backend` | 'numba' | Accelerated backend; 'numpy' for linear conventional TFM |
| `imaging_algorithm` | 'tfm' | 'tfm', 'cf_tfm', 'phase_tfm', 'incoherent' |
| `interpolation` | 'linear' | 'linear' or 'nearest' (Numba only) |
| `numba_threads` | 4 | CPU threads; reserve resources for acquisition |
| `save_image` | True | Static image MAT and PNG export |
| `ascan_tx`, `ascan_rx` | 1, 1 | Live displayed pair, one-based |
| `amplitude_reference` | 'peak' | Live per-frame peak; 'first' for fixed reference |
| `ascan_ylim`, `max_session_s` | None, 60.0 | Live amplitude limits and session duration |

The existing voltage field is readback-only (100 V negative pulse); the code does not program voltage. The initial profile is 3–64 elements, 10–100 Hz, 50 MHz, 30–50 microseconds, 20 dB gain, 100 ns pulse width and signed 8-bit samples. These are software validation bounds, not absolute equipment ratings.

## Imaging and output

Conventional TFM coherently sums time-aligned analytic signals using direct L-L travel times. CF-TFM weights by amplitude coherence; phase-weighted TFM weights by phase consistency. Incoherent DAS sums magnitudes. The last three methods use individual Tx/Rx traces rather than reciprocal pre-summing. Coherence weighting may also suppress real weak reflectors; compare with conventional TFM. The geometry assumes a flat contact array on a homogeneous isotropic medium; no wedge, multiview or GPU imaging is implemented.

Finite acquisition produces `experiment_*/fmc.npz` and `fmc.mat`, with validated averaged RF and time/metadata, plus `session.npz`, optional `warmup.npz`, configuration and diagnostics. With `save_image=True`, `tfm_script_*.mat` contains complex image, display dB, coordinates, coverage and settings; `tfm_image.png` and `ascan_comparison.png` contain figures. Offline exports go beside the input file; PNGs can overwrite previous figures there. Use separate folders for algorithm comparisons. Raw data are not modified by imaging blanking/filtering. Near-surface echoes can be suppressed and clipped RF cannot be recovered by post-processing.

## Performance (measured on Windows, 8 December 2026)

64 × 64 FMC, 2501 samples/trace, 30 × 55 mm image, four Numba threads; user-reported v1.7 benchmark on stored experimental RF:

| Pixel spacing | Cached NumPy | Numba | Speedup | Relative max complex error | Delay tables (old/new) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.5 mm | 0.763 s | 0.417 s | 1.83× | 1.64e-6 | 98.59 / 3.90 MB |
| 0.2 mm | 2.641 s | 0.626 s | 4.22× | 1.69e-6 | 606.80 / 24.01 MB |

Live test at an approximately 1.28 s FMC interval (consistent with 50 Hz) displayed 45 images, skipped zero between displayed sequences, and ended normally with zero reported rejected/dropped callbacks and stream loss. Late-frame processing was about 0.77–0.80 s. The live screenshot does not independently establish the pixel setting. These are test results, not guaranteed performance on other hardware.

```powershell
.\.venv\Scripts\python.exe benchmark_tfm.py 'C:\data\fmc.npz' --threads 4
```

Benchmark is offline; warmed timing excludes hardware acquisition and plotting. `rf_s` and `das_s` are preprocessing and beamforming stage timings.

## Source layout

| File(s) | Role |
| --- | --- |
| main_experiment.py, fn_experiment.py | Static workflow and exports |
| main_exp_live.py | Continuous capture and display |
| main_fmc.py, fmc_settings.py, fmc_config.py, fmc_buffer.py | Native finite capture, configuration, assembly |
| tpac.py, sdk_loader.py, TpacFifoBridge.cs, build_bridge.ps1 | SDK and native bridge |
| hardware_profile.py, hardware_local.example.py, experiment_validation.py | Instrument profile and validation |
| fn_tfm.py, fn_tfm_live.py, tfm.py | Reference RF processing and reconstruction |
| fn_tfm_numba.py | Accelerated algorithms |
| benchmark_tfm.py, test_*.py | Performance and regression tests |
| tpac_config_reference.py, single_channel_50mhz.txt | Legacy configuration helpers/reference |

## Troubleshooting

- Connection failure: check power, Ethernet, IPv4, TCP port and competing AOS clients. Do not disable security controls globally.
- Identity mismatch: verify actual serial, firmware and clock. Do not bypass the checks; other devices require validation.
- SDK or bridge failure: check x64 Python, .NET Framework compiler, SDK path and matching DLL versions. Rebuild after SDK changes.
- No images: check callback counts, missing records, warm-up rejection and quality diagnostics; do not ignore stream loss.
- Slow live imaging: benchmark offline, use 4 or fewer threads initially, coarsen grid and check RF stage timing. Full FMC nominal interval is N/PRF with one shot per transmitter. Skipped display frames are distinct from lost RF callbacks.

## Attribution and distribution

The low-level parallel DAS approach is adapted from [ARIM](https://github.com/ndtatbristol/arim), University of Bristol NDT group. Retain `ARIM_LICENSE.txt` (MIT, copyright 2016–2025 arim contributors). The complete ARIM package is not required. Coherence algorithms are local additions. No project-wide open-source license is asserted here; the repository owner must confirm institutional ownership, third-party permissions and choose a license before public distribution. Vendor SDK, manuals, installers, DLLs, local settings and experimental datasets are not bundled.

The release-cleanup changes centralize device identity/network settings in `hardware_local.py` (ignored by Git); 32 software tests passed after this change. The cleaned package has not been retested on physical TPAC hardware. Retain the original validated v1.7 installation as a reference.
