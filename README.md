# RK GifBoard

[![CI](https://github.com/sameeeyy/RK-GifBoard/actions/workflows/ci.yml/badge.svg)](https://github.com/sameeeyy/RK-GifBoard/actions/workflows/ci.yml)

Create images and animations and send them to the screen of the **Royal Kludge RK S98** keyboard (French version, connected by USB).

RK GifBoard replaces the screen part of the RK software. Keys, macros and lighting stay in the RK software.

This is an independent project, not affiliated with Royal Kludge. The application's interface is in French.

## Install

On 64-bit Windows, download the ZIP file from the [latest release](https://github.com/sameeeyy/RK-GifBoard/releases/latest), extract it, and open `RK GifBoard.exe`. Python is not needed. Keep the whole `RK GifBoard` folder together.

The program is not signed, so Windows may show a warning the first time you open it.

### From source

You need Windows, [Python 3.13](https://www.python.org/downloads/) or later, and Git.

```powershell
git clone https://github.com/sameeeyy/RK-GifBoard.git
cd RK-GifBoard
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m rk_gifboard
```

To build the Windows program yourself:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

This creates `dist\RK GifBoard\RK GifBoard.exe`. The program needs the whole `RK GifBoard` folder: if you move it, move the entire folder. `packaging\make_release.py` then gathers the licenses and creates the ZIP file.

## Use

1. Connect the keyboard with its USB cable and close the RK software.
2. Open an image, a GIF or a video, or choose a theme.
3. Adjust the framing, the start and end, the text and the colours.
4. Click "Envoyer au clavier" (Send to keyboard) and leave the cable connected until the end.

Nothing is sent to the keyboard unless you click.

## Pages

- **Éditeur** (Editor): the preview shows the colours and speed to expect on the keyboard. Drag the orange handles on the film strip to choose the start and end.
- **Thèmes** (Themes): four animations with colours and text you can choose.
- **GIF en ligne** (Online GIFs): search GIPHY or KLIPY. You need a free key: create it on their website, then paste it into the settings. It is stored in Windows Credential Manager.
- **Bibliothèque** (Library): your saved animations, ready to reopen. Online GIFs are saved as links, because the services do not allow keeping a copy.

## Keyboard limits

| Limit | Value |
|---|---|
| Screen size | 320 × 172 pixels |
| Number of images | 60 at most |
| Speed | about 5 images per second |
| Sending time | about 13 seconds per image, so 13 minutes for 60 |
| Connection | USB cable only |

- The keyboard's knob does not respond while sending.
- The animation already on the keyboard is replaced. It cannot be read back.
- Each send probably wears the keyboard's memory slightly. Avoid unnecessary sends.
- The risk is low, but not zero. RK GifBoard never touches the firmware.
- What the screen shows after a cancelled send is not known yet.

## Where is my data?

In `%LOCALAPPDATA%\RK GifBoard`: library, settings, send counter and error log. The search key is never written there.

The program used to be called RK Studio. On first launch, RK GifBoard copies the data from `%LOCALAPPDATA%\RK Studio` and finds your key. The old folder is not changed: you can delete it afterwards.

## Develop

After installing from source:

```powershell
.\.venv\Scripts\python.exe -m pytest -n 4
.\.venv\Scripts\python.exe -m pre_commit run --all-files
.\.venv\Scripts\python.exe -m rk_gifboard --simulation
```

- `pre_commit` checks code style and security with Ruff, and looks for secrets with detect-secrets. `python -m pre_commit install` runs it on every commit.
- GitHub Actions repeats these checks and the tests on every push to `main` and every pull request.
- Once a month, GitHub Actions also looks for known vulnerabilities in the dependencies with pip-audit.
- `python -m rk_gifboard` opens the window; `--simulation` uses a fake keyboard and sends nothing.
- `python -m rk_gifboard status` shows the keyboard's status without sending anything.
- `python -m rk_gifboard send-test` simulates sending a test image; `--real` actually sends it, after confirmation.
- The tests never use the real keyboard.

## Project layout

| Folder | Contents |
|---|---|
| `rk_gifboard/protocol` | packets, USB connection and sending to the keyboard |
| `rk_gifboard/media` | opening and converting images and videos |
| `rk_gifboard/themes` | built-in animations |
| `rk_gifboard/providers` | GIPHY and KLIPY search |
| `rk_gifboard/library` | animations saved on disk |
| `rk_gifboard/ui` | window and pages |
| `tests` | tests, organised like the code |
| `packaging` | icon and Windows program build |
| `docs` | [design and protocol](docs/conception.md) (in French), [implementation plan](docs/plan-de-realisation.md) |

## License

The source code is under the [MIT License](LICENSE).

The packaged Windows program also contains third-party software, including x264 and x265, and is distributed as a whole under the GNU GPL version 3. Details are in its `licenses` folder.
