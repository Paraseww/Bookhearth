"""Windows power-throttles programs without a visible window (EcoQoS), which made speech about 10x slower
(0.5x real time instead of 5x, measured 2026-12-11). This asks for full speed for Echo's own process only;
no Windows setting is changed and it ends with the program.
"""
import ctypes
import logging
import os

logger = logging.getLogger(__name__)

_PROCESS_POWER_THROTTLING = 4
_EXECUTION_SPEED = 1


class _ThrottlingState(ctypes.Structure):
    _fields_ = [("Version", ctypes.c_uint32), ("ControlMask", ctypes.c_uint32), ("StateMask", ctypes.c_uint32)]


def _kernel32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    return k


def ask_for_full_speed(kernel32=None) -> bool:
    """True when Windows agreed. Never raises: older Windows just stays as it is."""
    if kernel32 is None and os.name != "nt":
        return False
    try:
        k = kernel32 or _kernel32()
        state = _ThrottlingState(1, _EXECUTION_SPEED, 0)
        ok = bool(k.SetProcessInformation(k.GetCurrentProcess(), _PROCESS_POWER_THROTTLING,
                                          ctypes.byref(state), ctypes.sizeof(state)))
    except (OSError, AttributeError):
        ok = False
    if not ok:
        logger.info("Windows kept its power saving on: speech may be slower")
    return ok
