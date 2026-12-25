import runpy
import sys
import winreg
from pathlib import Path

import pytest

from rk_gifboard import startup
from rk_gifboard.startup import Startup
from rk_gifboard.ui import app

PROGRAM = Path(r"D:\Mes programmes\RK GifBoard\RK GifBoard.exe")
COMMAND = r'"D:\Mes programmes\RK GifBoard\RK GifBoard.exe" --background'
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


class FakeKey:
    def __init__(self, values, writable):
        self.values, self.writable = values, writable

    def __enter__(self):
        return self

    def __exit__(self, *error):
        pass


class FakeRegistry:
    """Registre en mémoire, avec les mêmes appels et les mêmes erreurs que `winreg`."""

    HKEY_CURRENT_USER, REG_SZ, KEY_READ, KEY_SET_VALUE = (
        winreg.HKEY_CURRENT_USER,
        winreg.REG_SZ,
        winreg.KEY_READ,
        winreg.KEY_SET_VALUE,
    )

    def __init__(self):
        self.keys, self.refuses = {}, False

    def OpenKey(self, root, path, reserved=0, access=winreg.KEY_READ):  # noqa: N802 - nom de winreg
        assert root == winreg.HKEY_CURRENT_USER
        if self.refuses:
            raise PermissionError(5, "Accès refusé")
        if path not in self.keys:
            raise FileNotFoundError(2, "clé absente")
        return FakeKey(self.keys[path], access == winreg.KEY_SET_VALUE)

    def CreateKey(self, root, path):  # noqa: N802 - nom de winreg
        if not self.refuses:
            self.keys.setdefault(path, {})
        return self.OpenKey(root, path, 0, winreg.KEY_SET_VALUE)

    def QueryValueEx(self, key, name):  # noqa: N802 - nom de winreg
        return key.values[name] if name in key.values else self._absent()

    def SetValueEx(self, key, name, reserved, kind, value):  # noqa: N802 - nom de winreg
        assert key.writable
        key.values[name] = (value, kind)

    def DeleteValue(self, key, name):  # noqa: N802 - nom de winreg
        assert key.writable
        if name not in key.values:
            self._absent()
        del key.values[name]

    def _absent(self):
        raise FileNotFoundError(2, "valeur absente")


@pytest.fixture
def registry(monkeypatch):
    registry = FakeRegistry()
    monkeypatch.setattr(startup, "winreg", registry)
    return registry


def test_the_real_registry_is_out_of_reach():
    with pytest.raises(AssertionError, match="registre"):
        Startup(PROGRAM).enabled()


def test_turning_on_then_off_leaves_nothing(registry):
    registry.keys[RUN] = {"Autre": ("autre.exe", winreg.REG_SZ)}
    ours = Startup(PROGRAM)
    assert not ours.enabled()
    ours.set(True)
    assert ours.enabled() and registry.keys[RUN]["RK GifBoard"] == (COMMAND, winreg.REG_SZ)
    ours.set(False)
    assert not ours.enabled() and registry.keys == {RUN: {"Autre": ("autre.exe", winreg.REG_SZ)}}
    ours.set(False)  # déjà retiré ailleurs


def test_works_without_the_windows_key(registry):
    Startup(PROGRAM).set(False)
    assert registry.keys == {}
    Startup(PROGRAM).set(True)
    assert Startup(PROGRAM).enabled()


@pytest.mark.parametrize("first, enabled", [(2, True), (3, False), (6, True), (7, False)])
def test_follows_the_choice_made_in_the_task_manager(registry, first, enabled):
    Startup(PROGRAM).set(True)
    registry.keys[APPROVED] = {"RK GifBoard": (bytes([first]) + bytes(11), 3)}
    assert Startup(PROGRAM).enabled() == enabled
    Startup(PROGRAM).set(True)  # cocher la case l'emporte sur l'ancien choix
    assert Startup(PROGRAM).enabled()


def test_another_copy_of_the_program_is_not_this_one(registry):
    Startup(Path(r"C:\Ancien\RK GifBoard.exe")).set(True)
    assert not Startup(PROGRAM).enabled()
    Startup(PROGRAM).set(True)
    assert registry.keys[RUN] == {"RK GifBoard": (COMMAND, winreg.REG_SZ)}
    assert Startup(Path(str(PROGRAM).upper())).enabled()  # Windows ignore la casse


def test_a_path_too_long_for_windows_is_refused(registry):
    with pytest.raises(OSError):
        Startup(Path("C:\\" + "a" * 250 + ".exe")).set(True)
    assert registry.keys == {}


def test_unreadable_registry_means_off(registry):
    registry.refuses = True
    assert not Startup(PROGRAM).enabled()
    with pytest.raises(OSError):
        Startup(PROGRAM).set(True)


def test_only_the_built_program_can_start_with_windows(monkeypatch, registry):
    assert startup.current() is None  # depuis les sources
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(PROGRAM))
    startup.current().set(True)
    assert registry.keys[RUN]["RK GifBoard"][0] == COMMAND


LAUNCHER = Path(startup.__file__).parents[1] / "packaging" / "launch.py"


@pytest.mark.parametrize(
    "arguments, expected",
    [
        ([], (False, None, False)),
        (["--background"], (False, None, True)),
        (["--simulation", "--background"], (True, None, True)),
        (["a.gif"], (False, "a.gif", False)),
    ],
)
def test_the_built_program_reads_its_arguments(monkeypatch, arguments, expected):
    calls = []
    monkeypatch.setattr(app, "main", lambda simulation, file, background: calls.append((simulation, file, background)))
    monkeypatch.setattr(sys, "argv", ["RK GifBoard.exe", *arguments])
    with pytest.raises(SystemExit):
        runpy.run_path(str(LAUNCHER), run_name="__main__")
    assert calls == [expected]


@pytest.mark.parametrize("arguments", [[], ["--simulation"], ["--background"], ["--simulation", "--background"]])
def test_python_m_opens_the_window(monkeypatch, arguments):
    calls = []
    monkeypatch.setattr(app, "main", lambda **options: calls.append(options))
    monkeypatch.setattr(sys, "argv", ["rk_gifboard", *arguments])
    with pytest.raises(SystemExit):
        runpy.run_module("rk_gifboard", run_name="__main__")
    assert calls == [{"simulation": "--simulation" in arguments, "background": "--background" in arguments}]
