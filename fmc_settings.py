# Start with three transmitters and three receivers. Then 8, then 64.
ELEMENT_COUNT = 3
SLOT_US = 100000.0  # after validation: 20000 (50 Hz aggregate shot target)
RANGE_US = 50.0
SAMPLE_HZ = 50_000_000
GAIN_DB = 20.0
PULSE_WIDTH_NS = 100
REPORTED_VOLTAGE_V = 100  # exported setting, not a physical measurement
# Native FMC reception uses a distinct trace for each receiver.
# Multiple complete matrices per run; no plotting while the pulser is enabled.
# Imaging parameters must be entered from probe certificate / calibration.
PITCH_MM = None
VELOCITY_M_S = 6320.0
TIME_ZERO_US = 0.0
PIXEL_MM = 0.5
DEPTH_MM = 50.0

# Keep the pulser enabled across the startup and measurement matrices.
WARMUP_MATRICES = 1
FMC_REPEATS = 2
# Diagnostic threshold, not a calibrated transducer sensitivity criterion.
EMPTY_TRACE_PTP_COUNTS = 2
