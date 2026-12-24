"""Travail hors du fil de l'interface, en ne gardant que la demande la plus récente."""

import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal


class LatestTask(QObject):
    """Une tâche à la fois. Une nouvelle demande remplace celle qui attend et rend l'ancien résultat caduc."""

    done = Signal(object)
    error = Signal(object)
    _returned = Signal(object, object)

    def __init__(self, parent: QObject | None = None, must_finish: bool = False):
        """`must_finish` : la tâche commencée se termine même si le programme se ferme."""
        super().__init__(parent)
        self._daemon = not must_finish
        self._running = False
        self._next: Callable[[], object] | None = None
        self._returned.connect(self._on_returned)

    def submit(self, work: Callable[[], object]) -> None:
        self._next = work
        if not self._running:
            self._start()

    def _start(self) -> None:
        work, self._next = self._next, None
        self._running = True
        threading.Thread(target=self._run, args=(work,), daemon=self._daemon).start()

    def _run(self, work: Callable[[], object]) -> None:
        result = error = None
        try:
            result = work()
        except Exception as caught:
            error = caught
        try:
            self._returned.emit(result, error)
        except RuntimeError:
            pass  # la fenêtre a été détruite entre-temps

    def _on_returned(self, result: object, error: object) -> None:
        self._running = False
        if self._next:
            self._start()
        elif error is not None:
            self.error.emit(error)
        else:
            self.done.emit(result)
