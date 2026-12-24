import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path

import pytest
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from rk_gifboard.ui import single_window
from rk_gifboard.ui.single_window import SingleWindow
from rk_gifboard.windows import SingleUse


@pytest.fixture
def name():
    """Jamais le nom du vrai programme, peut-être ouvert."""
    return f"RK GifBoard test {uuid.uuid4()}"


@pytest.fixture
def first(qtbot, name):
    first = SingleWindow(name)
    first.shown = []
    first.show_wanted.connect(first.shown.append)
    assert first.claim(None)
    yield first
    first.close()


ROOT = Path(single_window.__file__).parents[2]
_CLAIM = """
import os, sys
from PySide6.QtCore import QCoreApplication
from rk_gifboard.ui.single_window import SingleWindow

app = QCoreApplication([])
claimed = SingleWindow(sys.argv[1]).claim(sys.argv[2] or None)
os._exit(10 + claimed)  # sans rien fermer, comme un plantage
"""


def claim_elsewhere(qtbot, name, file="", folder=None):
    """Un second lancement, dans un vrai second programme."""
    environment = os.environ | {"PYTHONPATH": str(ROOT)}
    program = subprocess.Popen([sys.executable, "-c", _CLAIM, name, file], cwd=folder, env=environment)  # noqa: S603
    try:
        qtbot.waitUntil(lambda: program.poll() is not None, timeout=30_000)
    finally:
        program.kill()
        program.wait()
    assert program.returncode in (10, 11)
    return program.returncode == 11


def send_raw(qtbot, name, data):
    """Un message quelconque. Rend la réponse, vide si la connexion a été coupée sans réponse."""
    socket = QLocalSocket()
    socket.connectToServer(name)
    assert socket.waitForConnected(2000)
    socket.write(data)
    state = QLocalSocket.LocalSocketState.UnconnectedState
    qtbot.waitUntil(lambda: socket.canReadLine() or socket.state() == state)
    answer = bytes(socket.readAll())
    socket.abort()
    return answer


def test_second_launch_shows_the_first_window(qtbot, name, first):
    assert claim_elsewhere(qtbot, name) is False
    assert first.shown == [""]
    assert claim_elsewhere(qtbot, name) is False  # autant de fois que voulu
    assert first.shown == ["", ""]


def test_file_dropped_on_the_icon_opens_in_the_first_window(qtbot, name, first, tmp_path):
    file = tmp_path / "été 日本.gif"
    file.write_bytes(b"x")
    assert claim_elsewhere(qtbot, name, str(file)) is False
    assert claim_elsewhere(qtbot, name, file.name, folder=tmp_path) is False
    assert [Path(shown) for shown in first.shown] == [file, file]


@pytest.mark.parametrize(
    "message",
    [
        b"C:\\absent\\rien.gif\n",
        b"\\\\serveur\\partage\\a.gif\n",
        b"//serveur/partage/a.gif\n",
        b"\\\\.\\pipe\\x\n",
        b"\\\\?\\C:\\Windows\\win.ini\n",
        b"file:///C:/Windows/win.ini\n",
        b"C:\\Windows\n",
        b"pyproject.toml\n",
        b"C:\\Windows\\win.ini\x00\n",
        b"\xff\xfe\n",
    ],
)
def test_anything_but_an_existing_local_file_is_not_opened(qtbot, name, first, message):
    assert send_raw(qtbot, name, message) == b"ok\n"
    assert first.shown == [""]


def test_oversized_message_is_cut_off(qtbot, name, first):
    assert send_raw(qtbot, name, b"a" * 300_000) == b""
    assert first.shown == []


def test_silent_connection_is_cut_off(qtbot, name, first, monkeypatch):
    monkeypatch.setattr(single_window, "_ANSWER_S", 0.05)
    assert send_raw(qtbot, name, b"sans fin de ligne") == b""
    assert first.shown == []
    monkeypatch.undo()
    assert claim_elsewhere(qtbot, name) is False


def test_only_the_same_user_can_connect(first):
    assert first._server.socketOptions() == QLocalServer.SocketOption.UserAccessOption


def test_stale_server_name_is_recovered(qtbot, name):
    assert claim_elsewhere(qtbot, name) is True  # puis arrêté brutalement
    window = SingleWindow(name)
    assert window.claim(None)
    assert claim_elsewhere(qtbot, name) is False
    window.close()


@pytest.mark.parametrize("listening", [False, True])
def test_a_first_window_that_never_answers_does_not_block_the_launch(qtbot, name, monkeypatch, listening):
    monkeypatch.setattr(single_window, "_ANSWER_S", 0.2)
    lock, server = SingleUse(f"{name} (fenêtre)"), QLocalServer()
    if listening:
        assert server.listen(name)
    window = SingleWindow(name)
    # Même fil que le serveur : il ne peut pas répondre.
    assert window.claim(None)
    window.close()
    server.close()
    lock.release()


def test_launch_takes_over_from_a_window_that_is_closing(qtbot, name, first):
    results, started = [], threading.Event()

    def launch():
        second = SingleWindow(name)
        started.set()
        results.append(second.claim(None))
        second.close()

    first._server.close()  # ne répond plus, mais garde encore le nom
    thread = threading.Thread(target=launch)
    thread.start()
    assert started.wait(5)
    first.close()
    qtbot.waitUntil(lambda: not thread.is_alive())
    assert results == [True]


def test_closing_leaves_no_server(qtbot, name, first):
    first.close()
    socket = QLocalSocket()
    socket.connectToServer(name)
    assert not socket.waitForConnected(200)
    SingleUse(f"{name} (fenêtre)").release()


_PROGRAM = """
import sys, threading
from rk_gifboard.ui import app

name, role = sys.argv[1], sys.argv[2]
file = sys.argv[3] if len(sys.argv) > 3 else None
create, single = app.create_window, app.SingleWindow
app.SingleWindow = lambda real_name: single(name)

def watched(simulation, tray):
    assert role == "first", "le second lancement a ouvert une fenêtre"
    window = create(simulation, tray)
    opened, load = window.open_again, window.open_file
    window.open_file = lambda path: print("fichier", path.name, flush=True)
    window.open_again = lambda file="": (opened(file), print("montrée", window.isVisible(), flush=True), window.quit())
    app.QTimer.singleShot(0, lambda: print("prête", flush=True))
    window.lighting_panel.set_on(True)
    return window

from PySide6.QtCore import QTimer
app.QTimer = QTimer
app.create_window = watched
code = app.main(simulation=True, file=file)
print("fils", [t.name for t in threading.enumerate() if t.name in ("eclairage", "envoi")], flush=True)
sys.exit(code)
"""


def test_two_real_launches(name, tmp_path):
    """Le démarrage complet : le second confie son fichier et sort, puis « Quitter » ne laisse rien."""
    file = tmp_path / "a.gif"
    file.write_bytes(b"x")
    command = [sys.executable, "-c", _PROGRAM, name]

    def launch(folder, *arguments):
        folder.mkdir()
        environment = os.environ | {"LOCALAPPDATA": str(folder), "PYTHONIOENCODING": "utf-8"}
        return subprocess.Popen(  # noqa: S603
            [*command, *arguments], cwd=ROOT, env=environment, stdout=subprocess.PIPE, encoding="utf-8"
        )

    first = launch(tmp_path / "un", "first")
    try:
        assert first.stdout.readline().strip() == "prête"
        second = launch(tmp_path / "deux", "second", str(file))
        assert second.wait(60) == 0
        assert list((tmp_path / "deux").iterdir()) == []  # aucun réglage lu ou créé
        assert first.wait(60) == 0
        assert first.stdout.read().split("\n")[:3] == ["fichier a.gif", "montrée True", "fils []"]
    finally:
        first.kill()
        first.wait()
        first.stdout.close()
