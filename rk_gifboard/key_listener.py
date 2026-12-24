"""Écoute des touches du clavier RK par « Raw Input », pour l'effet réactif.

Windows envoie une copie des frappes : le programme n'est jamais sur leur chemin et ne peut ni les ralentir ni les
bloquer. Une touche devient ici une position dans `KEYS`, et rien d'autre ne sort de ce fichier. Ne jamais écrire dans
le journal une touche, un code, une position, un nombre de touches, ni le texte d'une erreur, qui peut en contenir.
"""

import ctypes
import logging
import time
from collections.abc import Callable
from ctypes import wintypes
from threading import Event, Lock, Thread, current_thread

from .lighting.scancodes import key_index

log = logging.getLogger(__name__)

_DEVICES = ("VID_258A&PID_0241", "VID_258A&PID_0150")  # le S98 par câble, et le récepteur 2,4 GHz
_REPEAT = 1.1  # secondes : un peu plus que le plus long délai de répétition de Windows
_NAME_LIFE = 10.0  # secondes : Windows peut donner à un autre clavier le numéro d'un clavier débranché

# Marques d'un événement
_BREAK, _E0, _E1 = 1, 2, 4
_NUM_LOCK = 0x45


class KeyFilter:
    """Décide si un événement est une nouvelle frappe du clavier RK. Ne retient que les touches tenues."""

    def __init__(self, clock: Callable[[], float]):
        self._clock = clock
        self._held: dict[int, float] = {}  # position -> instant du dernier appui reçu
        self._in_pause = False

    def accept(self, make_code: int, flags: int, device_name: str) -> int | None:
        name = device_name.upper()
        if not any(device in name for device in _DEVICES):
            return None
        # Pause envoie E1 1D, puis le code de Verr. num sans aucune marque.
        in_pause, self._in_pause = self._in_pause, bool(flags & _E1)
        if flags & _E1 or (in_pause and make_code == _NUM_LOCK):
            return None
        index = key_index(make_code, bool(flags & _E0))
        if index is None:
            return None
        if flags & _BREAK:
            self._held.pop(index, None)
            return None
        # Une touche tenue se répète. Sans nouvelle depuis longtemps, c'est que son relâchement s'est perdu
        # (PC verrouillé, clavier débranché) : on l'oublie.
        now = self._clock()
        self._held = {key: last for key, last in self._held.items() if now - last <= _REPEAT}
        repeated = index in self._held
        self._held[index] = now
        return None if repeated else index


# --- Appels à Windows ---

_WM_NULL, _WM_INPUT = 0x0000, 0x00FF
_HWND_MESSAGE = -3
_RIDEV_REMOVE, _RIDEV_INPUTSINK = 0x001, 0x100
_RID_INPUT, _RIDI_DEVICENAME = 0x10000003, 0x20000007
_RIM_TYPEKEYBOARD = 1
_FAILED = 0xFFFFFFFF


class _Device(ctypes.Structure):
    _fields_ = [
        ("usUsagePage", wintypes.USHORT),
        ("usUsage", wintypes.USHORT),
        ("dwFlags", wintypes.DWORD),
        ("hwndTarget", wintypes.HWND),
    ]


class _Header(ctypes.Structure):
    _fields_ = [
        ("dwType", wintypes.DWORD),
        ("dwSize", wintypes.DWORD),
        ("hDevice", wintypes.HANDLE),
        ("wParam", wintypes.WPARAM),
    ]


class _Keyboard(ctypes.Structure):
    _fields_ = [
        ("MakeCode", wintypes.USHORT),
        ("Flags", wintypes.USHORT),
        ("Reserved", wintypes.USHORT),
        ("VKey", wintypes.USHORT),
        ("Message", wintypes.UINT),
        ("ExtraInformation", wintypes.ULONG),
    ]


class _RawInput(ctypes.Structure):
    _fields_ = [
        ("header", _Header),
        ("keyboard", _Keyboard),
        ("rest", ctypes.c_ubyte * 8),  # RAWINPUT a la taille d'un événement de souris, plus long
    ]


_KEYBOARD_SIZE = ctypes.sizeof(_Header) + ctypes.sizeof(_Keyboard)
_user32 = ctypes.WinDLL("user32", use_last_error=True)


def _function(name, restype, *argtypes):
    f = getattr(_user32, name)
    f.restype, f.argtypes = restype, argtypes
    return f


_P, _DW, _INT, _UINT, _BOOL = ctypes.c_void_p, wintypes.DWORD, ctypes.c_int, wintypes.UINT, wintypes.BOOL
_TEXT, _HWND = wintypes.LPCWSTR, wintypes.HWND
_MESSAGE = (_HWND, _UINT, wintypes.WPARAM, wintypes.LPARAM)

_create_window = _function("CreateWindowExW", _HWND, _DW, _TEXT, _TEXT, _DW, _INT, _INT, _INT, _INT, _HWND, _P, _P, _P)
_destroy_window = _function("DestroyWindow", _BOOL, _HWND)
_register = _function("RegisterRawInputDevices", _BOOL, _P, _UINT, _UINT)
_get_message = _function("GetMessageW", _INT, _P, _HWND, _UINT, _UINT)
_post_message = _function("PostMessageW", _BOOL, *_MESSAGE)
_default = _function("DefWindowProcW", ctypes.c_ssize_t, *_MESSAGE)
_raw_input = _function("GetRawInputData", _UINT, _P, _UINT, _P, _P, _UINT)
_device_info = _function("GetRawInputDeviceInfoW", _UINT, _P, _UINT, _P, _P)


def _register_keyboards(flags: int, window: int | None) -> bool:
    device = _Device(1, 6, flags, window)  # page 1, usage 6 : les claviers
    return bool(_register(ctypes.byref(device), 1, ctypes.sizeof(device)))


def _open_window() -> int | None:
    """Fenêtre invisible du fil courant, qui reçoit une copie des frappes. None si Windows refuse.

    « STATIC » est une classe fournie par Windows. Les frappes arrivent dans la file du fil, où la boucle les lit
    elle-même : pas besoin d'une procédure de fenêtre écrite en Python.
    """
    window = _create_window(0, "STATIC", None, 0, 0, 0, 0, 0, _HWND_MESSAGE, None, None, None)
    if window and _register_keyboards(_RIDEV_INPUTSINK, window):
        return window
    log.warning("Windows refuse l'écoute des touches (erreur %d)", ctypes.get_last_error())
    if window:
        _destroy_window(window)
    return None


def _close_window(window: int) -> None:
    _register_keyboards(_RIDEV_REMOVE, None)
    _destroy_window(window)


def _read(handle: int) -> tuple[int | None, int, int] | None:
    """Clavier, code et marques d'un événement."""
    raw = _RawInput()
    size = _UINT(ctypes.sizeof(raw))
    try:
        copied = _raw_input(handle, _RID_INPUT, ctypes.byref(raw), ctypes.byref(size), ctypes.sizeof(_Header))
        if copied == _FAILED or copied < _KEYBOARD_SIZE or raw.header.dwType != _RIM_TYPEKEYBOARD:
            return None
        return raw.header.hDevice, raw.keyboard.MakeCode, raw.keyboard.Flags
    finally:
        ctypes.memset(ctypes.byref(raw), 0, ctypes.sizeof(raw))  # la frappe ne reste pas en mémoire


def _device_name(device: int) -> str:
    """Nom du clavier, vide s'il vient d'être débranché."""
    size = _UINT()
    if _device_info(device, _RIDI_DEVICENAME, None, ctypes.byref(size)) == _FAILED or not size.value:
        return ""
    name = ctypes.create_unicode_buffer(size.value)
    if _device_info(device, _RIDI_DEVICENAME, name, ctypes.byref(size)) == _FAILED:
        return ""
    return name.value


# --- L'écoute ---


class KeyListener:
    """Donne à `on_key` la position dans `KEYS` de chaque touche frappée sur le clavier RK.

    `on_key` est appelé dans le fil de l'écoute. Il doit être bref, et ne jamais attendre le fil qui appelle `stop()`
    ni un verrou que celui-ci tient : `stop()` attend la fin de l'appel en cours.
    """

    def __init__(self, on_key: Callable[[int], None]):
        self._on_key = on_key
        self._lock = Lock()  # un seul démarrage ou arrêt à la fois
        self._thread: Thread | None = None
        self._stopping = Event()
        self._window: int | None = None

    def start(self) -> bool:
        """Rend la main quand Windows a accepté ou refusé. Ne pas appeler depuis `on_key`."""
        with self._lock:
            if self._thread:
                if self._thread.is_alive() and not self._stopping.is_set():
                    return True
                self._thread.join()  # arrêté depuis `on_key`, ou de lui-même
            self._window, self._stopping, ready = None, Event(), Event()
            self._thread = Thread(target=self._run, args=(self._stopping, ready), name="touches", daemon=True)
            try:
                self._thread.start()
            except RuntimeError:
                log.warning("L'écoute des touches n'a pas pu démarrer : plus de fil disponible")
                self._thread = None
                return False
            ready.wait()
            if self._window is None:
                self._thread.join()
                self._thread = None
                return False
            return True

    def stop(self) -> None:
        """Au retour, `on_key` ne sera plus appelé. Depuis `on_key` lui-même, l'appel en cours est le dernier."""
        if current_thread() is self._thread:
            self._stopping.set()  # vu dès le retour de `on_key` ; s'attendre soi-même bloquerait
            return
        with self._lock:
            if self._thread:
                self._stopping.set()
                _post_message(self._window, _WM_NULL, 0, 0)  # réveille la boucle
                self._thread.join()
                self._thread = None

    def _run(self, stopping: Event, ready: Event) -> None:
        try:
            window = self._window = _open_window()
        finally:
            ready.set()
        if window is None:
            return
        try:
            self._listen(stopping)
        finally:
            _close_window(window)

    def _listen(self, stopping: Event) -> None:
        keys = KeyFilter(time.monotonic)
        names: dict[int, tuple[str, float]] = {}  # nom de chaque clavier, et quand il a été demandé
        message = wintypes.MSG()
        failed = False
        while not stopping.is_set():  # avant d'attendre : `on_key` a pu demander l'arrêt
            received = _get_message(ctypes.byref(message), None, 0, 0)
            if stopping.is_set():
                return
            if received <= 0:
                log.warning("L'écoute des touches s'est arrêtée d'elle-même")
                return
            if message.message == _WM_INPUT:
                try:
                    self._handle(message.lParam, keys, names)
                except Exception as error:
                    # Une seule fois : une ligne par erreur donnerait le nombre de touches frappées.
                    if not failed:
                        log.error("Touche ignorée par l'effet réactif (%s)", type(error).__name__)
                    failed = True
            _default(message.hWnd, message.message, message.wParam, message.lParam)

    def _handle(self, handle: int, keys: KeyFilter, names: dict[int, tuple[str, float]]) -> None:
        event = _read(handle)
        if event is None:
            return
        device, make_code, flags = event
        if not device:  # frappe simulée par un programme
            return
        name, asked = names.get(device, ("", 0.0))
        now = time.monotonic()
        if not name or now - asked > _NAME_LIFE:
            name = _device_name(device)
            names[device] = name, now
        index = keys.accept(make_code, flags, name)
        if index is not None:
            self._on_key(index)
