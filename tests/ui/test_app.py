import shutil
import threading

import pytest
from PIL import Image

from rk_gifboard import key_listener, messages, windows
from rk_gifboard.lighting import output
from rk_gifboard.media.animation import Animation, Frame
from rk_gifboard.protocol import discovery, transport, wireless
from rk_gifboard.protocol.packets import CMD_LIGHT
from rk_gifboard.protocol.transport import FakeTransport, LatestTransport
from rk_gifboard.ui import app
from tests.ui.test_lighting_controller import FakeListener
from tests.ui.test_lighting_panel import FakeStartup


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path


def old_data(local):
    library = local / "RK Studio" / "library"
    library.mkdir(parents=True)
    (library / "a.rkstudio").write_bytes(b"animation")
    (local / "RK Studio" / "settings.json").write_text("{}")


def test_a_new_user_gets_the_new_folder(local):
    app.adopt_old_data()
    assert app.data_folder() == local / "RK GifBoard"
    assert list(local.iterdir()) == []


def test_data_from_rk_studio_is_copied_and_the_original_kept(local):
    old_data(local)
    app.adopt_old_data()
    assert app.data_folder() == local / "RK GifBoard"
    for name in ("RK Studio", "RK GifBoard"):
        assert (local / name / "library" / "a.rkstudio").read_bytes() == b"animation"
        assert (local / name / "settings.json").exists()
    assert len(list(local.iterdir())) == 2


def test_existing_new_data_is_never_replaced(local):
    old_data(local)
    (local / "RK GifBoard").mkdir()
    (local / "RK GifBoard" / "settings.json").write_text("nouveau")
    app.adopt_old_data()
    assert (local / "RK GifBoard" / "settings.json").read_text() == "nouveau"
    assert not (local / "RK GifBoard" / "library").exists()


def test_a_failed_copy_keeps_using_the_old_folder_then_retries(local, monkeypatch):
    old_data(local)

    def broken(source, target, **options):
        target.mkdir()
        (target / "settings.json").write_text("incomplet")
        raise OSError("disque plein")

    with monkeypatch.context() as patch:
        patch.setattr(shutil, "copytree", broken)
        app.adopt_old_data()
    assert app.data_folder() == local / "RK Studio"
    app.adopt_old_data()
    assert app.data_folder() == local / "RK GifBoard"
    assert (local / "RK GifBoard" / "settings.json").read_text() == "{}"


@pytest.mark.parametrize("simulation, name", [(True, "lighting-simulation.json"), (False, "lighting.json")])
def test_lighting_settings_have_their_own_file(local, qtbot, monkeypatch, simulation, name):
    monkeypatch.setattr(app, "list_devices", lambda: [])
    window = app.create_window(simulation)
    qtbot.addWidget(window)
    window.show_page("lighting")
    window.show()
    window.lighting_panel.speed.setValue(80)
    window.close()
    assert [path.name for path in (local / "RK GifBoard").iterdir()] == [name]


def test_simulated_light_never_reuses_a_keyboard(local, qtbot, monkeypatch):
    opened = []

    class Seen(LatestTransport):
        def __init__(self):
            super().__init__()
            opened.append(self)

    monkeypatch.setattr(app, "LatestTransport", Seen)
    window = app.create_window(simulation=True)
    qtbot.addWidget(window)
    window.lighting_panel.set_on(True)
    qtbot.waitUntil(lambda: len(opened) == 1 and opened[0].count > 0)
    with qtbot.waitSignal(window.controller.finished):
        window._set_time()
    qtbot.waitUntil(lambda: len(opened) == 2 and opened[1].count > 0)
    assert opened[0].closed
    window.close()
    assert opened[1].closed and "eclairage" not in [thread.name for thread in threading.enumerate()]


@pytest.mark.parametrize("simulation", [True, False])
def test_the_real_listener_is_given_to_the_light(local, qtbot, monkeypatch, simulation):
    """Jamais lancé ici : seul le moteur allumé avec l'effet réactif le demande."""
    made = []
    assert app.KeyListener is key_listener.KeyListener
    monkeypatch.setattr(app, "KeyListener", lambda on_key: made.append(FakeListener(on_key)) or made[-1])
    monkeypatch.setattr(app, "list_devices", lambda: [])
    window = app.create_window(simulation)
    qtbot.addWidget(window)
    window.lighting_panel.effect_buttons["reactive"].click()
    [listener] = made
    assert not listener.listening
    window.lighting_panel.set_on(True)
    if simulation:
        qtbot.waitUntil(lambda: listener.listening)
    else:
        qtbot.waitUntil(lambda: window.lighting_panel.status.text() == messages.LIGHTING["absent"])
    window.close()
    assert listener.starts == simulation and not listener.listening


@pytest.mark.parametrize("simulation", [True, False])
def test_simulation_never_touches_the_windows_startup(local, qtbot, monkeypatch, simulation):
    ours = FakeStartup(on=True)
    monkeypatch.setattr(app.startup, "current", lambda: ours)
    monkeypatch.setattr(app, "list_devices", lambda: [])
    window = app.create_window(simulation)
    qtbot.addWidget(window)
    window.lighting_panel.startup_box.click()
    assert ours.asked == ([] if simulation else [False])
    assert window.lighting_panel.startup_box.isEnabled() is not simulation


S98 = discovery.DeviceInfo(b"s98", 0x0241, 0x7017, 0xFF02, 0x0002, 520, 8)


class Real:
    """Le vrai programme, dont seuls la recherche du clavier, son accès et celle du logiciel RK sont simulés."""

    def __init__(self, qtbot, monkeypatch):
        # Ce que les simulations remplacent est bien ce que le programme utilise.
        assert app.list_devices is discovery.list_devices
        assert app.HidTransport is output.HidTransport is transport.HidTransport
        assert app.rk_software_running is discovery.rk_software_running
        assert app.idle_seconds is windows.idle_seconds
        self.idle = 0.0  # le PC des tests peut être inoccupé pour de vrai
        monkeypatch.setattr(app, "idle_seconds", lambda: self.idle)
        self.steps, self.keyboards, self.rk = [], [], False
        monkeypatch.setattr(app, "list_devices", lambda: [S98])
        monkeypatch.setattr(app, "HidTransport", self.open)
        monkeypatch.setattr(output, "HidTransport", self.open)
        monkeypatch.setattr(app, "rk_software_running", lambda: self.rk)
        self.window = app.create_window(simulation=False)
        self.window._device_timer.stop()  # seuls l'envoi et l'éclairage chercheront le logiciel RK
        qtbot.addWidget(self.window)

    def open(self, device):
        assert device == S98
        number = len(self.keyboards)
        keyboard = FakeTransport()
        keyboard.close = lambda: self.steps.append(f"ferme {number}")
        self.keyboards.append(keyboard)
        self.steps.append(f"ouvre {number}")
        return keyboard

    def commands(self, number):
        return {report[1] for report in self.keyboards[number].sent}


@pytest.fixture
def real(local, qtbot, monkeypatch):
    real = Real(qtbot, monkeypatch)
    yield real
    real.window.lighting.close()


def test_real_light_gives_the_keyboard_to_the_upload_then_comes_back(real, qtbot):
    window = real.window
    window.open_animation(Animation((Frame(Image.new("RGB", (320, 172), "red"), 1000),), "rouge"))
    qtbot.waitUntil(window.send_button.isEnabled)
    window.lighting_panel.set_on(True)
    qtbot.waitUntil(lambda: len(real.keyboards) == 1 and real.keyboards[0].sent != [])
    with qtbot.waitSignal(window.controller.finished) as signal:
        window.send()
    assert signal.args == ["done"]
    qtbot.waitUntil(lambda: len(real.keyboards) == 3 and real.keyboards[2].sent != [])
    assert real.steps == ["ouvre 0", "ferme 0", "ouvre 1", "ferme 1", "ouvre 2"]
    assert real.commands(0) == real.commands(2) == {CMD_LIGHT}
    assert CMD_LIGHT not in real.commands(1) and len(real.keyboards[1].sent) == 217


def test_real_light_and_upload_look_for_the_rk_software(real, qtbot):
    window = real.window
    window.lighting_panel.set_on(True)
    qtbot.waitUntil(lambda: len(real.keyboards) == 1 and real.keyboards[0].sent != [])
    assert window.lighting.release()
    real.rk = True
    window.lighting.resume()
    qtbot.waitUntil(lambda: window.lighting_panel.status.text() == messages.LIGHTING["rk_running"])
    with qtbot.waitSignal(window.controller.failed) as signal:
        window.controller.set_time(S98)
    assert signal.args == ["rk_running"]
    assert real.steps == ["ouvre 0", "ferme 0"]


def test_real_light_uses_the_receiver_only_without_the_cable(real, qtbot, monkeypatch):
    receiver, opened = discovery.DeviceInfo(b"recepteur", 0x0150, 0x0100, 0xFF02, 0x0002, 0, 64), []

    class Receiver:
        def __init__(self, device, cancelled):
            opened.append(device)

        def send(self, report):
            pass

        def ask_online(self):
            pass

        def online(self):
            return None

        def close(self):
            opened.append("fermé")

    assert output.WirelessTransport is wireless.WirelessTransport
    monkeypatch.setattr(output, "WirelessTransport", Receiver)
    monkeypatch.setattr(app, "list_devices", lambda: [receiver])
    window = real.window
    window.refresh_device()
    window.lighting_panel.set_on(True)
    qtbot.waitUntil(lambda: window.lighting_panel.status.text() == messages.LIGHTING["wireless"])
    assert opened == [receiver] and real.steps == []
    assert window.device_label.text() == "S98 en sans fil"
    real.idle = 300.0
    qtbot.waitUntil(lambda: window.lighting_panel.status.text() == messages.LIGHTING["idle"])

    monkeypatch.setattr(app, "list_devices", lambda: [receiver, S98])
    window.refresh_device()
    qtbot.waitUntil(lambda: real.steps == ["ouvre 0"] and real.keyboards[0].sent != [])
    assert opened == [receiver, "fermé"]
