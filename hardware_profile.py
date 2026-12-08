"""One-time instrument/probe profile, not manufacturer-certified limits.
Edit only after checking the actual probe/controller combination.
"""
from dataclasses import dataclass
from sdk_loader import DEFAULT_SDK

@dataclass(frozen=True)
class HardwareProfile:
    sdk: str = DEFAULT_SDK
    # Confirm once for this hardware, cabling and entire operating envelope.
    operating_envelope_confirmed: bool = False
    physical_mapping_confirmed: bool = False
    # Conservative initial envelope from tested experimental settings.
    # These are NOT the instrument's absolute capability ratings.
    elements: tuple = (3, 64)
    prf_hz: tuple = (10.0, 100.0)
    sample_rates_hz: tuple = (50e6,)
    range_us: tuple = (30.0, 50.0)
    gain_db: tuple = (20.0, 20.0)
    pulse_width_ns: tuple = (100.0, 100.0)
    # Readback only: voltage programming is not validated on this SDK/device.
    voltage_v: float = 100.0
    sample_bits: int = 8

# Local identity is intentionally unset in the distribution.
# Copy hardware_local.example.py to hardware_local.py and edit it.
try:
    from hardware_local import EXPECTED_SERIAL, DEVICE_IP, DEVICE_PORT, PROFILE_OVERRIDES
except ModuleNotFoundError as exc:
    if exc.name != 'hardware_local':
        raise
    EXPECTED_SERIAL, DEVICE_IP, DEVICE_PORT, PROFILE_OVERRIDES = '', '192.168.1.11', 5001, {}

PROFILE = HardwareProfile(**PROFILE_OVERRIDES)
