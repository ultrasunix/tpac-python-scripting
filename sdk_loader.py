"""TPAC Explorer 64/64, AOS 1.3.0.2 managed interface."""
import os
import sys
import struct
from pathlib import Path

DEFAULT_SDK = r"C:\Program Files\AOS\OEMPA 1.3.0.2"
_dll_handles = []
_loaded = None

def load_sdk(path):
    global _loaded
    path = Path(path).resolve()
    if _loaded is not None:
        if path != _loaded:
            raise RuntimeError("Restart Python before changing SDK version")
        return
    if os.name != "nt" or struct.calcsize("P") != 8:
        raise RuntimeError("Requires 64-bit Windows Python")
    for name in ("csDriverOEMPA.dll", "csDriverOEMPAmini.dll"):
        if not (path / name).is_file():
            raise FileNotFoundError(path / name)
    _dll_handles.append(os.add_dll_directory(str(path)))
    os.environ["PATH"] = str(path) + os.pathsep + os.environ["PATH"]
    sys.path.insert(0, str(path))
    from pythonnet import load
    load("netfx")
    import clr
    clr.AddReference(str(path / "csDriverOEMPA.dll"))
    clr.AddReference(str(path / "csDriverOEMPAmini.dll"))
    _loaded = path

