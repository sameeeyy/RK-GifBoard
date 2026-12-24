"""Petits appels à Windows : volume actuel, mise en veille, inactivité, nom réservé, premier plan et utilisateur."""

import ctypes
import getpass
import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


@contextmanager
def keep_awake() -> Iterator[None]:
    """Empêche la mise en veille du PC. À utiliser dans le fil qui fait le travail."""
    set_state = ctypes.windll.kernel32.SetThreadExecutionState
    set_state.argtypes, set_state.restype = [wintypes.DWORD], wintypes.DWORD
    set_state(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED)
    try:
        yield
    finally:
        set_state(_ES_CONTINUOUS)


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def idle_seconds() -> float:
    """Temps écoulé depuis la dernière action au clavier ou à la souris. Windows ne dit pas laquelle."""
    last = _LastInput(cbSize=ctypes.sizeof(_LastInput))
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)):
        return 0.0
    # Sur 32 bits comme `dwTime` : la différence reste juste quand le compteur repart de zéro, tous les 49,7 jours.
    elapsed = (ctypes.windll.kernel32.GetTickCount() - last.dwTime) & 0xFFFFFFFF
    # Une action notée un instant après l'heure lue donnerait 49 jours.
    return elapsed / 1000 if elapsed < 0x80000000 else 0.0


def allow_foreground() -> None:
    """Laisse un autre programme passer devant : Windows ne le permet qu'à celui que l'utilisateur vient de lancer."""
    any_process = wintypes.DWORD(-1)
    ctypes.windll.user32.AllowSetForegroundWindow(any_process)


def _user_name() -> str:
    """Domaine et nom de l'utilisateur, demandés à Windows plutôt qu'aux variables d'environnement."""
    sam_compatible, size = 2, wintypes.DWORD(1024)
    name = ctypes.create_unicode_buffer(size.value)
    ask = ctypes.windll.secur32.GetUserNameExW
    ask.restype = wintypes.BOOLEAN  # un seul octet : le reste du registre n'a pas de sens
    if ask(sam_compatible, name, ctypes.byref(size)):
        return name.value
    return getpass.getuser()


def user_key() -> str:
    """Texte court et stable, propre à l'utilisateur de Windows, qui ne montre pas son nom."""
    return hashlib.sha256(_user_name().encode()).hexdigest()[:16]


class SingleUse:
    """Nom réservé dans Windows : OSError si un autre programme le tient déjà.

    Sans « Global\\ » devant, il n'est réservé que dans la session de l'utilisateur.
    """

    _ALREADY_EXISTS = 183

    def __init__(self, name: str):
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.CreateMutexW.restype = wintypes.HANDLE
        self._kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._handle = self._kernel32.CreateMutexW(None, False, name)
        error = ctypes.get_last_error()
        # Sans poignée : le nom existe, mais un autre utilisateur le tient et Windows en refuse l'accès.
        if not self._handle or error == self._ALREADY_EXISTS:
            self.release()
            raise OSError("déjà utilisé")

    def release(self) -> None:
        if self._handle:
            self._kernel32.CloseHandle(self._handle)
            self._handle = None


def in_services_session() -> bool:
    """Vrai dans la session 0 (service, connexion SSH), où un nom avec ou sans « Global\\ » désigne le même objet."""
    kernel32, session = ctypes.windll.kernel32, wintypes.DWORD()
    return bool(kernel32.ProcessIdToSessionId(kernel32.GetCurrentProcessId(), ctypes.byref(session))) and (
        session.value == 0
    )


def _guid(text: str):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def _call(interface, index: int, *args) -> None:
    """Appelle la méthode numéro `index` d'une interface COM."""
    table = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    types = [type(a) if isinstance(a, ctypes._SimpleCData) else ctypes.c_void_p for a in args]
    method = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(table[index])
    method(interface, *args)


def _release(interface) -> None:
    if interface:
        table = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(interface)


def system_volume(default: int = 50) -> int:
    """Volume principal de Windows, de 0 à 100. Lecture seule."""
    ole32 = ctypes.OleDLL("ole32")
    try:
        ole32.CoInitializeEx(None, 0)
        initialized = True
    except OSError:
        initialized = False  # COM est déjà démarré autrement dans ce fil
    enumerator, device, volume = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        ole32.CoCreateInstance(
            _guid("BCDE0395-E52F-467C-8E3D-C4579291692E"),
            None,
            23,
            _guid("A95664D2-9614-4F35-A746-DE8DB63617E6"),
            ctypes.byref(enumerator),
        )
        # IMMDeviceEnumerator::GetDefaultAudioEndpoint(sortie, usage général)
        _call(enumerator, 4, ctypes.c_int(0), ctypes.c_int(0), ctypes.addressof(device))
        # IMMDevice::Activate(IAudioEndpointVolume)
        endpoint = _guid("5CDF2C82-841E-4546-9722-0CF74078229A")
        _call(device, 3, ctypes.addressof(endpoint), ctypes.c_uint(23), None, ctypes.addressof(volume))
        level = ctypes.c_float()
        # IAudioEndpointVolume::GetMasterVolumeLevelScalar
        _call(volume, 9, ctypes.addressof(level))
        return min(max(round(level.value * 100), 0), 100)
    except OSError:
        return default
    finally:
        for interface in (volume, device, enumerator):
            _release(interface)
        if initialized:
            ole32.CoUninitialize()
