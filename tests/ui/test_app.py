import shutil
import threading

import pytest

from rk_gifboard.protocol.transport import LatestTransport
from rk_gifboard.ui import app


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
