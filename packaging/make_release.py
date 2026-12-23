"""Réunit les licences et crée l'archive à publier. À lancer après build.ps1, avec le Python du projet."""

import shutil
import sys
from importlib.metadata import distribution, version
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "dist" / "RK GifBoard"
# Les paquets embarqués dans le programme, et l'adresse de leurs sources.
SOURCES = {
    "av": "https://github.com/PyAV-Org/PyAV",
    "PySide6": "https://code.qt.io/cgit/pyside/pyside-setup.git/",
    "shiboken6": "https://code.qt.io/cgit/pyside/pyside-setup.git/",
    "hidapi": "https://github.com/trezor/cython-hidapi",
    "pillow": "https://github.com/python-pillow/Pillow",
    "psutil": "https://github.com/giampaolo/psutil",
    "keyring": "https://github.com/jaraco/keyring",
    "jaraco.classes": "https://github.com/jaraco/jaraco.classes",
    "jaraco.context": "https://github.com/jaraco/jaraco.context",
    "jaraco.functools": "https://github.com/jaraco/jaraco.functools",
    "more-itertools": "https://github.com/more-itertools/more-itertools",
    "pywin32-ctypes": "https://github.com/enthought/pywin32-ctypes",
    "httpx": "https://github.com/encode/httpx",
    "httpcore": "https://github.com/encode/httpcore",
    "h11": "https://github.com/python-hyper/h11",
    "anyio": "https://github.com/agronholm/anyio",
    "certifi": "https://github.com/certifi/python-certifi",
    "idna": "https://github.com/kjd/idna",
    "pyinstaller": "https://github.com/pyinstaller/pyinstaller",
}
NOTICE = """RK GifBoard {version} - third-party software

RK GifBoard's own code is under the MIT License (see LICENSE.txt).
Its source code: https://github.com/sameeeyy/RK-GifBoard/tree/v{version}

This packaged Windows program also contains the software listed below, under
its own licenses. The FFmpeg build it includes contains x264 and x265, which
are under the GNU GPL. The packaged program as a whole is therefore
distributed under the GNU GPL version 3 (see GPL-3.0.txt).

Source code of the native libraries:
- FFmpeg: https://ffmpeg.org/download.html
- x264: https://code.videolan.org/videolan/x264
- x265: https://bitbucket.org/multicoreware/x265_git
- Build recipes used by PyAV: https://github.com/PyAV-Org/pyav-ffmpeg
- Qt (Qt, PySide6 and shiboken6 are used here under the GNU GPL version 3):
  https://download.qt.io/official_releases/qt/
- OpenSSL: https://www.openssl.org/source/
- Python {python}: https://www.python.org/downloads/source/

Python packages:
{packages}
"""


def main() -> None:
    if not (PROGRAM / "RK GifBoard.exe").is_file():
        sys.exit("Programme absent : lancez d'abord packaging\\build.ps1")
    licenses = PROGRAM / "licenses"
    if licenses.exists():
        shutil.rmtree(licenses)
    licenses.mkdir()
    shutil.copy(ROOT / "LICENSE", licenses / "LICENSE.txt")
    shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", licenses / "Python.txt")
    for name in SOURCES:
        for file in distribution(name).files or ():
            if "dist-info" in file.parts[0] and file.name.upper().startswith(("LICENSE", "COPYING", "AUTHORS")):
                target = licenses / name / file.name
                target.parent.mkdir(exist_ok=True)
                shutil.copy(file.locate(), target)
    shutil.copy(licenses / "hidapi" / "LICENSE-gpl3.txt", licenses / "GPL-3.0.txt")
    number = version("rk-gifboard")
    packages = "\n".join(f"- {name} {version(name)}: {url}" for name, url in SOURCES.items())
    python = ".".join(map(str, sys.version_info[:3]))
    text = NOTICE.format(version=number, python=python, packages=packages)
    (licenses / "THIRD-PARTY.txt").write_text(text, encoding="utf-8")
    archive = ROOT / "dist" / f"RK-GifBoard-{number}-windows"
    print(shutil.make_archive(str(archive), "zip", PROGRAM.parent, PROGRAM.name))


if __name__ == "__main__":
    main()
