"""
RK-S98 Protocol Driver - Native Windows HID Transport
"""
import ctypes
from ctypes import wintypes
from typing import Optional, Dict, Tuple

kernel32 = ctypes.windll.kernel32
hid = ctypes.windll.hid
setupapi = ctypes.windll.setupapi

GUID = ctypes.c_byte * 16

class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.c_size_t)
    ]

class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.ULONG),
        ("VendorID", wintypes.USHORT),
        ("ProductID", wintypes.USHORT),
        ("VersionNumber", wintypes.USHORT)
    ]

class HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT),
        ("UsagePage", wintypes.USHORT),
        ("InputReportByteLength", wintypes.USHORT),
        ("OutputReportByteLength", wintypes.USHORT),
        ("FeatureReportByteLength", wintypes.USHORT),
        ("Reserved", wintypes.USHORT * 17),
        ("NumberLinkCollectionNodes", wintypes.USHORT),
        ("NumberInputButtonCaps", wintypes.USHORT),
        ("NumberInputValueCaps", wintypes.USHORT),
        ("NumberInputDataIndices", wintypes.USHORT),
        ("NumberOutputButtonCaps", wintypes.USHORT),
        ("NumberOutputValueCaps", wintypes.USHORT),
        ("NumberOutputDataIndices", wintypes.USHORT),
        ("NumberFeatureButtonCaps", wintypes.USHORT),
        ("NumberFeatureValueCaps", wintypes.USHORT),
        ("NumberFeatureDataIndices", wintypes.USHORT)
    ]

# Setup Win32 function signatures
setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]

setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
setupapi.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]

setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL
setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p]

setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]

kernel32.CreateFileW.restype = ctypes.c_void_p
kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
    ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p
]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

hid.HidD_GetAttributes.restype = wintypes.BOOL
hid.HidD_GetAttributes.argtypes = [ctypes.c_void_p, ctypes.c_void_p]

hid.HidD_GetFeature.restype = wintypes.BOOL
hid.HidD_GetFeature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG]

hid.HidD_SetFeature.restype = wintypes.BOOL
hid.HidD_SetFeature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG]



class RKDeviceTransport:
    """Manages raw HID communication with the Royal Kludge RK-S98 keyboard."""
    
    TARGET_VID = 0x258A
    PID_WIRELESS = 0x0150  # 2.4G Wireless Dongle
    PID_WIRED = 0x0241     # Wired RK-S98 USB-C
    TARGET_PIDS = (PID_WIRELESS, PID_WIRED)
    
    def __init__(self):
        self.handles: Dict[str, ctypes.c_void_p] = {}
        self.device_info: Dict[str, dict] = {}
        self.is_connected = False
        self.active_pid: Optional[int] = None
        
    @property
    def is_wired(self) -> bool:
        return self.active_pid == self.PID_WIRED
        
    @property
    def is_wireless(self) -> bool:
        return self.active_pid == self.PID_WIRELESS

    @property
    def connection_mode_str(self) -> str:
        if self.is_wired:
            return "Wired USB-C (Full Screen Support)"
        elif self.is_wireless:
            return "2.4G Wireless Dongle (Screen Streaming requires USB-C Cable)"
        return "Unknown / Disconnected"
        
    def find_and_connect(self) -> bool:
        """Enumerate and connect to all relevant HID collections for RK-S98."""
        self.close()
        hid_guid = GUID()
        hid.HidD_GetHidGuid(ctypes.byref(hid_guid))
        
        # DIGCF_DEVICEINTERFACE | DIGCF_PRESENT = 0x12
        h_dev_info = setupapi.SetupDiGetClassDevsW(ctypes.byref(hid_guid), None, None, 0x12)
        if not h_dev_info:
            return False
            
        dev_index = 0
        matched = []
        
        while True:
            da = SP_DEVICE_INTERFACE_DATA()
            da.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
            if not setupapi.SetupDiEnumDeviceInterfaces(h_dev_info, None, ctypes.byref(hid_guid), dev_index, ctypes.byref(da)):
                break
            dev_index += 1
            
            req_size = wintypes.DWORD()
            setupapi.SetupDiGetDeviceInterfaceDetailW(h_dev_info, ctypes.byref(da), None, 0, ctypes.byref(req_size), None)
            if req_size.value == 0:
                continue
                
            buf = ctypes.create_string_buffer(req_size.value)
            cb_size = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 5
            ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0] = cb_size
            
            if setupapi.SetupDiGetDeviceInterfaceDetailW(h_dev_info, ctypes.byref(da), buf, req_size.value, None, None):
                path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
                if "vid_258a" in path.lower():
                    matched.append(path)
                    
        setupapi.SetupDiDestroyDeviceInfoList(h_dev_info)
        
        # If wired device (0x0241) is present, filter matched paths to prefer wired endpoints
        wired_paths = [p for p in matched if "pid_0241" in p.lower()]
        target_paths = wired_paths if wired_paths else matched
        
        # Open and identify matched endpoints
        for path in target_paths:
            h = kernel32.CreateFileW(
                path,
                0x80000000 | 0x40000000, # GENERIC_READ | GENERIC_WRITE
                0x01 | 0x02,             # FILE_SHARE_READ | FILE_SHARE_WRITE
                None,
                3,                       # OPEN_EXISTING
                0,
                None
            )
            if not h or h == ctypes.c_void_p(-1).value:
                # Fallback to query-only mode
                h = kernel32.CreateFileW(path, 0, 0x01 | 0x02, None, 3, 0, None)
                
            if h and h != ctypes.c_void_p(-1).value:
                attrs = HIDD_ATTRIBUTES()
                attrs.Size = ctypes.sizeof(HIDD_ATTRIBUTES)
                if hid.HidD_GetAttributes(h, ctypes.byref(attrs)):
                    preparsed = wintypes.LPVOID()
                    caps = HIDP_CAPS()
                    if hid.HidD_GetPreparsedData(h, ctypes.byref(preparsed)):
                        hid.HidP_GetCaps(preparsed, ctypes.byref(caps))
                        hid.HidD_FreePreparsedData(preparsed)
                        
                        col_info = {
                            "path": path,
                            "handle": h,
                            "vid": attrs.VendorID,
                            "pid": attrs.ProductID,
                            "version": attrs.VersionNumber,
                            "usage_page": caps.UsagePage,
                            "usage": caps.Usage,
                            "feature_len": caps.FeatureReportByteLength,
                            "input_len": caps.InputReportByteLength,
                            "output_len": caps.OutputReportByteLength,
                        }
                        
                        if self.active_pid is None:
                            self.active_pid = attrs.ProductID
                        
                        # Categorize by role:
                        if caps.UsagePage == 0xFF00 and caps.FeatureReportByteLength == 6:
                            self.handles["col06_cmd"] = h
                            self.device_info["col06_cmd"] = col_info
                        elif caps.UsagePage == 0xFF00 and caps.FeatureReportByteLength >= 520:
                            self.handles["col07_bulk"] = h
                            self.device_info["col07_bulk"] = col_info
                        elif caps.UsagePage == 0xFF01 and caps.FeatureReportByteLength == 8:
                            self.handles["col08_status"] = h
                            self.device_info["col08_status"] = col_info
                        elif caps.UsagePage == 0xFF02 and caps.Usage == 0x0002:
                            self.handles["col01_screen"] = h
                            self.device_info["col01_screen"] = col_info
                        elif caps.UsagePage == 0xFF02 and caps.Usage == 0x0001:
                            self.handles["col04_knob"] = h
                            self.device_info["col04_knob"] = col_info
                        else:
                            kernel32.CloseHandle(h)
                else:
                    kernel32.CloseHandle(h)
                    
        self.is_connected = ("col06_cmd" in self.handles or "col07_bulk" in self.handles)
        return self.is_connected

    def get_feature_len(self, handle_key: str, default: int = 520) -> int:
        """Get the exact FeatureReportByteLength for the endpoint."""
        info = self.device_info.get(handle_key)
        if info and info.get("feature_len", 0) > 0:
            return info["feature_len"]
        return default
        
    def get_feature(self, handle_key: str, report_id: int, length: int) -> Optional[bytes]:
        """Read a feature report from the specified endpoint handle."""
        h = self.handles.get(handle_key)
        if not h:
            return None
        buf = ctypes.create_string_buffer(length)
        buf[0] = report_id
        if hid.HidD_GetFeature(h, buf, length):
            return bytes(buf.raw)
        return None
        
    def set_feature(self, handle_key: str, data: bytes) -> bool:
        """Send a feature report to the specified endpoint handle, padded to endpoint feature_len."""
        h = self.handles.get(handle_key)
        if not h:
            return False
            
        req_len = self.get_feature_len(handle_key, default=len(data))
        if len(data) < req_len:
            data = data + b'\x00' * (req_len - len(data))
        elif len(data) > req_len and req_len > 0:
            data = data[:req_len]
            
        buf = ctypes.create_string_buffer(data, len(data))
        ok = bool(hid.HidD_SetFeature(h, buf, len(data)))
        return ok
        
    def read_input_report(self, handle_key: str, length: int = 8) -> Optional[bytes]:
        """Read an 8-byte HID Input Report from the device using ReadFile."""
        h = self.handles.get(handle_key)
        if not h:
            return None
        buf = ctypes.create_string_buffer(length)
        bytes_read = wintypes.DWORD()
        ok = kernel32.ReadFile(h, buf, length, ctypes.byref(bytes_read), None)
        if ok and bytes_read.value >= length:
            return bytes(buf.raw[:bytes_read.value])
        return None

    def close(self):
        """Close all open Win32 device handles."""
        for name, h in list(self.handles.items()):
            if h and h != ctypes.c_void_p(-1).value:
                kernel32.CloseHandle(h)
        self.handles.clear()
        self.device_info.clear()
        self.is_connected = False
        self.active_pid = None
