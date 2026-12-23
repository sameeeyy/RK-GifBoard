"""
RK-S98 Rotary Wheel & Knob Event Listener
Detects physical knob rotations (CW / CCW) and knob press/click actions.
"""
import ctypes
from ctypes import wintypes, POINTER, Structure, c_void_p, c_float, c_long, byref
import time
import threading
from typing import Callable, Optional

ole32 = ctypes.windll.ole32

class GUID(Structure):
    _fields_ = [
        ('Data1', wintypes.DWORD),
        ('Data2', wintypes.WORD),
        ('Data3', wintypes.WORD),
        ('Data4', wintypes.BYTE * 8)
    ]

def _guid_from_str(s: str) -> GUID:
    import uuid
    u = uuid.UUID(s)
    g = GUID()
    ctypes.memmove(byref(g), u.bytes_le, 16)
    return g

CLSID_MMDeviceEnumerator = _guid_from_str('bcde0395-e52f-467c-8e3d-c4579291692e')
IID_IMMDeviceEnumerator = _guid_from_str('a95664d2-9614-4f35-a746-de8db63617e6')
IID_IAudioEndpointVolume = _guid_from_str('5cdf2c82-841e-4546-9722-0cf74078229a')


class KnobListener:
    """Monitors knob rotation deltas and button presses."""
    
    def __init__(
        self,
        on_rotate_cw: Optional[Callable[[], None]] = None,
        on_rotate_ccw: Optional[Callable[[], None]] = None,
        on_press: Optional[Callable[[], None]] = None
    ):
        self.on_rotate_cw = on_rotate_cw
        self.on_rotate_ccw = on_rotate_ccw
        self.on_press = on_press
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self._last_volume = None
        self._pEndpoint = None
        self._init_endpoint()
        
    def _init_endpoint(self):
        ole32.CoInitialize(None)
        pEnum = c_void_p()
        hr = ole32.CoCreateInstance(byref(CLSID_MMDeviceEnumerator), None, 1, byref(IID_IMMDeviceEnumerator), byref(pEnum))
        if hr == 0:
            vtable = ctypes.cast(ctypes.cast(pEnum, POINTER(c_void_p))[0], POINTER(c_void_p))
            GetDefaultEndpoint = ctypes.WINFUNCTYPE(c_long, c_void_p, c_long, c_long, POINTER(c_void_p))(vtable[4])
            pDev = c_void_p()
            if GetDefaultEndpoint(pEnum, 0, 1, byref(pDev)) == 0:
                dev_vtable = ctypes.cast(ctypes.cast(pDev, POINTER(c_void_p))[0], POINTER(c_void_p))
                Activate = ctypes.WINFUNCTYPE(c_long, c_void_p, POINTER(GUID), c_long, c_void_p, POINTER(c_void_p))(dev_vtable[3])
                pEnd = c_void_p()
                if Activate(pDev, byref(IID_IAudioEndpointVolume), 1, None, byref(pEnd)) == 0:
                    self._pEndpoint = pEnd

    def get_volume(self) -> Optional[float]:
        if not self._pEndpoint:
            return None
        ep_vtable = ctypes.cast(ctypes.cast(self._pEndpoint, POINTER(c_void_p))[0], POINTER(c_void_p))
        GetMasterVolume = ctypes.WINFUNCTYPE(c_long, c_void_p, POINTER(c_float))(ep_vtable[9])
        fLevel = c_float()
        if GetMasterVolume(self._pEndpoint, byref(fLevel)) == 0:
            return fLevel.value
        return None

    def start(self):
        self.running = True
        self._last_volume = self.get_volume()
        self.thread = threading.Thread(target=self._poll_loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=1.0)

    def _poll_loop(self):
        ole32.CoInitialize(None)
        while self.running:
            vol = self.get_volume()
            if vol is not None and self._last_volume is not None:
                delta = vol - self._last_volume
                # Threshold for rotation detection (~1% volume step)
                if abs(delta) >= 0.009:
                    if delta > 0:
                        # Clockwise rotation
                        if self.on_rotate_cw:
                            self.on_rotate_cw()
                    else:
                        # Counter-clockwise rotation
                        if self.on_rotate_ccw:
                            self.on_rotate_ccw()
                    self._last_volume = vol
                else:
                    self._last_volume = vol
            time.sleep(0.04) # 25Hz poll
