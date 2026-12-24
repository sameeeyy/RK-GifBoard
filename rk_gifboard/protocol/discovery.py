"""Recherche du S98 parmi les périphériques HID. Lecture seule : rien n'est envoyé."""

import ctypes
from collections.abc import Iterator
from ctypes import wintypes
from dataclasses import dataclass
from typing import Literal

import psutil

VENDOR_ID = 0x258A
PID_WIRED = 0x0241
PID_WIRELESS = 0x0150
KNOWN_VERSION = 0x7017
RK_SOFTWARE = "devicedriver.exe"

Status = Literal["ready", "unknown_version", "wireless_only", "absent", "unsupported"]


@dataclass(frozen=True)
class DeviceInfo:
    path: bytes
    pid: int
    version: int
    usage_page: int
    usage: int
    feature_len: int
    input_len: int


@dataclass(frozen=True)
class Selection:
    status: Status
    device: DeviceInfo | None


def _is_screen(d: DeviceInfo) -> bool:
    shape = (d.usage_page, d.usage, d.feature_len, d.input_len)
    return d.pid == PID_WIRED and shape == (0xFF02, 0x0002, 520, 8)


def select_device(found: list[DeviceInfo]) -> Selection:
    screens = [d for d in found if _is_screen(d)]
    for device in screens:
        if device.version == KNOWN_VERSION:
            return Selection("ready", device)
    if screens:
        return Selection("unknown_version", screens[0])
    pids = {d.pid for d in found}
    if not pids:
        return Selection("absent", None)
    if PID_WIRELESS in pids and PID_WIRED not in pids:
        return Selection("wireless_only", None)
    return Selection("unsupported", None)


def select_light_device(found: list[DeviceInfo]) -> Selection:
    """Pour l'éclairage : comme `select_device`, mais sans câble le récepteur 2,4 GHz convient aussi."""
    if all(d.pid != PID_WIRED for d in found):
        for device in found:
            if device.pid == PID_WIRELESS and (device.usage_page, device.usage) == (0xFF02, 0x0002):
                return Selection("ready", device)
    return select_device(found)


def rk_software_running() -> bool:
    return any((p.info["name"] or "").lower() == RK_SOFTWARE for p in psutil.process_iter(["name"]))


# --- Énumération Windows ---

_DIGCF_PRESENT_INTERFACES = 0x12
_SHARE_READ_WRITE = 0x03
_OPEN_EXISTING = 3
_INVALID_HANDLE = ctypes.c_void_p(-1).value
_HIDP_STATUS_SUCCESS = 0x00110000


class _Guid(ctypes.Structure):
    _fields_ = [("data", ctypes.c_byte * 16)]


class _InterfaceData(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", _Guid),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.c_size_t),
    ]


class _Attributes(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.ULONG),
        ("VendorID", wintypes.USHORT),
        ("ProductID", wintypes.USHORT),
        ("VersionNumber", wintypes.USHORT),
    ]


class _Caps(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT),
        ("UsagePage", wintypes.USHORT),
        ("InputReportByteLength", wintypes.USHORT),
        ("OutputReportByteLength", wintypes.USHORT),
        ("FeatureReportByteLength", wintypes.USHORT),
        ("Rest", wintypes.USHORT * 27),
    ]


def _function(dll, name, restype, *argtypes):
    f = getattr(dll, name)
    f.restype, f.argtypes = restype, argtypes
    return f


_P, _DW, _BOOL = ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL
_setupapi, _hid, _kernel32 = (ctypes.WinDLL(n) for n in ("setupapi", "hid", "kernel32"))

_get_class_devs = _function(_setupapi, "SetupDiGetClassDevsW", _P, _P, _P, _P, _DW)
_enum_interfaces = _function(_setupapi, "SetupDiEnumDeviceInterfaces", _BOOL, _P, _P, _P, _DW, _P)
_interface_detail = _function(_setupapi, "SetupDiGetDeviceInterfaceDetailW", _BOOL, _P, _P, _P, _DW, _P, _P)
_destroy_list = _function(_setupapi, "SetupDiDestroyDeviceInfoList", _BOOL, _P)
_create_file = _function(_kernel32, "CreateFileW", _P, wintypes.LPCWSTR, _DW, _DW, _P, _DW, _DW, _P)
_close_handle = _function(_kernel32, "CloseHandle", _BOOL, _P)
_hid_guid = _function(_hid, "HidD_GetHidGuid", None, _P)
_get_attributes = _function(_hid, "HidD_GetAttributes", ctypes.c_ubyte, _P, _P)
_get_preparsed = _function(_hid, "HidD_GetPreparsedData", ctypes.c_ubyte, _P, _P)
_free_preparsed = _function(_hid, "HidD_FreePreparsedData", ctypes.c_ubyte, _P)
_get_caps = _function(_hid, "HidP_GetCaps", ctypes.c_long, _P, _P)


def _hid_paths() -> Iterator[str]:
    guid = _Guid()
    _hid_guid(ctypes.byref(guid))
    devices = _get_class_devs(ctypes.byref(guid), None, None, _DIGCF_PRESENT_INTERFACES)
    if devices in (None, _INVALID_HANDLE):
        return
    try:
        index = 0
        data = _InterfaceData(cbSize=ctypes.sizeof(_InterfaceData))
        while _enum_interfaces(devices, None, ctypes.byref(guid), index, ctypes.byref(data)):
            index += 1
            size = _DW()
            _interface_detail(devices, ctypes.byref(data), None, 0, ctypes.byref(size), None)
            if not size.value:
                continue
            buffer = ctypes.create_string_buffer(size.value)
            # Taille de l'en-tête de la structure, selon un Python 64 ou 32 bits.
            header = 8 if ctypes.sizeof(_P) == 8 else 6
            _DW.from_buffer(buffer).value = header
            if _interface_detail(devices, ctypes.byref(data), buffer, size.value, None, None):
                yield ctypes.wstring_at(ctypes.addressof(buffer) + 4)
    finally:
        _destroy_list(devices)


def _describe(path: str) -> DeviceInfo | None:
    # Accès 0 : on lit la description du périphérique sans pouvoir lui écrire.
    handle = _create_file(path, 0, _SHARE_READ_WRITE, None, _OPEN_EXISTING, 0, None)
    if handle in (None, _INVALID_HANDLE):
        return None
    try:
        attributes = _Attributes(Size=ctypes.sizeof(_Attributes))
        if not _get_attributes(handle, ctypes.byref(attributes)) or attributes.VendorID != VENDOR_ID:
            return None
        preparsed = _P()
        if not _get_preparsed(handle, ctypes.byref(preparsed)):
            return None
        try:
            caps = _Caps()
            if _get_caps(preparsed, ctypes.byref(caps)) != _HIDP_STATUS_SUCCESS:
                return None
        finally:
            _free_preparsed(preparsed)
        return DeviceInfo(
            path=path.encode(),
            pid=attributes.ProductID,
            version=attributes.VersionNumber,
            usage_page=caps.UsagePage,
            usage=caps.Usage,
            feature_len=caps.FeatureReportByteLength,
            input_len=caps.InputReportByteLength,
        )
    finally:
        _close_handle(handle)


def list_devices() -> list[DeviceInfo]:
    return [d for path in _hid_paths() if "vid_258a" in path.lower() and (d := _describe(path))]
