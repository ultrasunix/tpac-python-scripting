"""Copy to hardware_local.py; keep that file out of version control."""
EXPECTED_SERIAL = ''  # enter serial from the actual instrument / vendor utility
DEVICE_IP = '192.168.1.11'
DEVICE_PORT = 5001
PROFILE_OVERRIDES = {
    # 'sdk': r'C:\Program Files\AOS\OEMPA 1.3.0.2',
    'operating_envelope_confirmed': False,
    'physical_mapping_confirmed': False,
    # Set True only after independent verification of the actual equipment.
}
