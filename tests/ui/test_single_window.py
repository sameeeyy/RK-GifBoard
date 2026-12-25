import os
import re
import subprocess
import sys
import threading
import uuid
from pathlib import Path

import pytest
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from rk_gifboard.ui import single_window
from rk_gifboard.ui.single_window import SingleWindow
from rk_gifboard.windows import SingleUse, user_key


@pytest.fixture
def name():
    """Jamais le nom du vrai programme, peut-être ouvert."""
    return f"RK GifBoard test {uuid.uuid4()}"


@pytest.fixture
def first(qtbot, name):
    first = SingleWindow(name)
    first.shown = []
    first.show_wanted.connect(first.shown.append)
    first.refused = []
    first.network_file_refused.connect(lambda: first.refused.append(1))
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
    assert [Path(shown) for shown in first.shown] == [file, file] and first.refused == []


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
    assert send_raw(qtbot, first._name, message) == b"ok\n"
    assert first.shown == [""]


@pytest.mark.parametrize(
    "path, network",
    [
        ("\\\\serveur\\partage\\été.gif", True),
        ("//serveur/partage/a.gif", True),
        ("\\\\?\\UNC\\serveur\\partage\\a.gif", True),
        ("\\\\?\\C:\\Windows\\win.ini", False),
        ("\\\\.\\pipe\\x", False),
        ("C:\\absent\\rien.gif", False),
        ("", False),
    ],
)
def test_a_network_file_is_refused_aloud_and_never_touched(qtbot, first, monkeypatch, path, network):
    touched = []

    class Watched(type(Path())):
        def is_file(self):
            touched.append(str(self))
            return False

    monkeypatch.setattr(single_window, "Path", Watched)
    assert send_raw(qtbot, first._name, f"{path}\n".encode()) == b"ok\n"
    assert first.shown == [""] and first.refused == [1] * network
    assert touched == ([path] if path.startswith("C:") else [])


def test_oversized_message_is_cut_off(qtbot, name, first):
    assert send_raw(qtbot, first._name, b"a" * 300_000) == b""
    assert first.shown == []


def test_silent_connection_is_cut_off(qtbot, name, first, monkeypatch):
    monkeypatch.setattr(single_window, "_ANSWER_S", 0.05)
    assert send_raw(qtbot, first._name, b"sans fin de ligne") == b""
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
    window, server = SingleWindow(name), QLocalServer()
    lock = SingleUse(f"{window._name} (fenêtre)")
    if listening:
        assert server.listen(window._name)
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
    socket.connectToServer(first._name)
    assert not socket.waitForConnected(200)
    SingleUse(f"{first._name} (fenêtre)").release()


def test_a_message_waiting_when_closing_starts_is_not_accepted(qtbot, first, tmp_path):
    file = tmp_path / "a.gif"
    file.write_bytes(b"x")
    socket = QLocalSocket()
    socket.connectToServer(first._name)
    assert socket.waitForConnected(2000)
    qtbot.waitUntil(lambda: first._server.findChildren(QLocalSocket) != [])
    first.stop_answering()
    socket.write(f"{file}\n".encode())
    qtbot.waitUntil(lambda: socket.state() == QLocalSocket.LocalSocketState.UnconnectedState)
    assert bytes(socket.readAll()) == b"" and first.shown == []


def test_each_windows_user_has_their_own_window(name, monkeypatch):
    monkeypatch.setattr(single_window, "_ANSWER_S", 0.05)
    windows = []
    for user in ("aaaa", "bbbb"):
        monkeypatch.setattr(single_window, "user_key", lambda user=user: user)
        windows.append(SingleWindow(name))
        assert windows[-1].claim(None)
        assert windows[-1]._lock and windows[-1]._server.isListening()
    assert windows[0]._name != windows[1]._name
    for window in windows:
        window.close()


def test_user_key_is_stable_and_hides_the_name():
    key = user_key()
    assert key == user_key() and re.fullmatch("[0-9a-f]{16}", key)
    assert os.environ["USERNAME"].lower() not in key


def test_two_users_have_different_keys(monkeypatch):
    keys = set()
    for name in ("PC\\anne", "PC\\zoé", "DOMAINE\\anne"):
        monkeypatch.setattr("rk_gifboard.windows._user_name", lambda name=name: name)
        keys.add(user_key())
    assert len(keys) == 3


# --- Démarrage complet, dans de vrais programmes ---

# Chaque test fournit `prepare`, appelée avant que la fenêtre soit reliée au reste.
_PROGRAM = """
import sys, threading
from PySide6.QtCore import QTimer
from rk_gifboard.ui import app, single_window

name = sys.argv[1]
create, single = app.create_window, app.SingleWindow
app.SingleWindow = lambda real_name: single(name)

def say(*words):
    print(*words, flush=True)

def prepare(window):
    say("ouverte")

{scenario}

def watched(simulation, tray):
    window = create(simulation, tray)
    window.open_file = lambda path: say("fichier", path.name)
    prepare(window)
    return window

app.create_window = watched
background = "--background" in sys.argv
files = [a for a in sys.argv[2:] if a != "--background"]
code = app.main(simulation=True, file=files[0] if files else None, background=background)
say("fils", [t.name for t in threading.enumerate() if t.name in ("eclairage", "envoi")])
sys.exit(code)
"""

_SHOW_THEN_QUIT = """
def prepare(window):
    opened = window.open_again
    window.open_again = lambda file="": (opened(file), say("montrée", window.isVisible()), window.quit())
    window.lighting_panel.set_on(True)
    QTimer.singleShot(0, lambda: say("prête"))
"""


@pytest.fixture
def launch(name, tmp_path):
    programs = []

    def launch(folder, scenario, *arguments):
        local = tmp_path / folder
        local.mkdir()
        environment = os.environ | {"LOCALAPPDATA": str(local), "PYTHONIOENCODING": "utf-8"}
        programs.append(
            subprocess.Popen(  # noqa: S603
                [sys.executable, "-c", _PROGRAM.replace("{scenario}", scenario), name, *arguments],
                cwd=ROOT,
                env=environment,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                encoding="utf-8",
            )
        )
        return programs[-1]

    yield launch
    for program in programs:
        program.kill()
        program.communicate()


def test_two_real_launches(launch, tmp_path):
    """Le second confie son fichier et sort, puis « Quitter » ne laisse rien."""
    file = tmp_path / "a.gif"
    file.write_bytes(b"x")
    first = launch("un", _SHOW_THEN_QUIT)
    assert first.stdout.readline().strip() == "prête"
    second = launch("deux", "", str(file))
    assert second.wait(60) == 0
    assert "ouverte" not in second.stdout.read()
    assert list((tmp_path / "deux").iterdir()) == []  # ni réglage ni journal
    assert first.wait(60) == 0
    assert first.stdout.read().splitlines() == ["fichier a.gif", "montrée True", "fils []"]


_START_NEAR_CLOCK = """
app.Tray.available = lambda self: True

def prepare(window):
    opened = window.open_again
    window.open_again = lambda file="": (opened(file), say("montrée", window.isVisible()), window.quit())
    QTimer.singleShot(300, lambda: say("visible", window.isVisible(), window.lighting_panel.is_on()))
"""


def test_real_launch_near_the_clock(launch):
    """Sans fenêtre ni éclairage non demandé. Un second lancement discret ne montre rien, un lancement normal si."""
    first = launch("un", _START_NEAR_CLOCK, "--background")
    assert first.stdout.readline().strip() == "visible False False"
    second = launch("deux", "", "--background")
    assert second.wait(60) == 0 and "ouverte" not in second.stdout.read()
    third = launch("trois", "")
    assert third.wait(60) == 0
    assert first.wait(60) == 0
    assert first.stdout.read().splitlines() == ["montrée True", "fils []"]


_TELL_THEN_QUIT = """
def prepare(window):
    refused = window.refuse_network_file
    window.refuse_network_file = lambda: (refused(), say(window.isVisible(), window.message_label.text()), window.quit())
    QTimer.singleShot(0, lambda: say("prête"))
"""


def test_network_file_from_a_real_second_launch_is_refused_aloud(launch):
    first = launch("un", _TELL_THEN_QUIT)
    assert first.stdout.readline().strip() == "prête"
    second = launch("deux", "", r"\\serveur.invalid\partage\a.gif")
    assert second.wait(60) == 0 and "ouverte" not in second.stdout.read()
    assert first.wait(60) == 0
    assert first.stdout.read().splitlines() == [
        "True Ce fichier est sur le réseau : ouvrez-le depuis la fenêtre.",
        "fils []",
    ]


_HIDDEN = """
from PySide6.QtWidgets import QWidget

def prepare(window):
    window.tray.available = lambda: True
    window.lighting_panel.set_on(True)
    timer, goal = QTimer(window, interval=10), []

    def look():
        output = window.lighting._engine._output
        light = output and output._transport
        if light is None or not light.count:
            return
        if not goal:
            window.close()
            say("cachée", not window.isVisible())
            # Se cacher ne suffit pas à quitter, mais fermer une autre fenêtre, sans parent, le ferait.
            other = QWidget()
            other.show()
            say("autre fermée", other.close())
            goal.append(light.count + 10)
        elif light.count >= goal[0]:
            timer.stop()
            say("toujours là")
            window.quit()

    timer.timeout.connect(look)
    timer.start()
"""


def test_the_program_stays_alive_while_its_window_is_hidden(launch):
    program = launch("un", _HIDDEN)
    assert program.wait(60) == 0
    assert program.stdout.read().splitlines() == ["cachée True", "autre fermée True", "toujours là", "fils []"]


_CLOSING = """
def prepare(window):
    # Un envoi dont l'annulation ne finit que sur ordre du test.
    window.controller._launch(lambda: sys.stdin.readline() and "cancelled")
    window._confirm = lambda title, text: True
    QTimer.singleShot(0, lambda: (window.quit(), say("annulation")))
"""
_REFUSED = """
ask = single_window._ask

def told(*arguments):
    accepted = ask(*arguments)
    say("accepté" if accepted else "refusé")
    return accepted

single_window._ask = told
single_window._ANSWER_S = 30
"""


def test_file_handed_over_while_closing_opens_in_the_second_launch(launch, tmp_path):
    file = tmp_path / "a.gif"
    file.write_bytes(b"x")
    first = launch("un", _CLOSING)
    assert first.stdout.readline().strip() == "annulation"
    quits = "\ndef prepare(window):\n    QTimer.singleShot(0, window.quit)\n"
    second = launch("deux", _REFUSED + quits, str(file))
    assert second.stdout.readline().strip() == "refusé"
    first.stdin.write("fin\n")
    first.stdin.flush()
    assert first.wait(60) == 0 and second.wait(60) == 0
    lines = second.stdout.read().splitlines()
    assert "accepté" not in lines and "fichier a.gif" in lines
    assert "fichier" not in first.stdout.read()


_SHUTDOWN = """
def prepare(window):
    def shut_down():
        app.QApplication.instance().commitDataRequest.emit(None)
        say("arrêtée", window._ended)
        window.quit()

    window.lighting_panel.set_on(True)
    QTimer.singleShot(0, shut_down)
"""


def test_windows_shutdown_signal_reaches_the_window(launch):
    program = launch("un", _SHUTDOWN)
    assert program.wait(60) == 0
    assert program.stdout.read().splitlines() == ["arrêtée True", "fils []"]


def test_warnings_from_before_the_log_are_kept(launch, name, tmp_path):
    lock = SingleUse(f"{SingleWindow(name)._name} (fenêtre)")
    quits = "single_window._ANSWER_S = 0.1\ndef prepare(window):\n    QTimer.singleShot(0, window.quit)\n"
    program = launch("un", quits)
    assert program.wait(60) == 0
    lock.release()
    journal = (tmp_path / "un" / "RK GifBoard" / "journal.txt").read_text(encoding="utf-8")
    assert journal.count("ne répond pas") == 1
    assert os.environ["USERNAME"] not in journal and user_key() not in journal
