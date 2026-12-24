# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

RK GifBoard is a Windows-only PySide6 application for the Royal Kludge RK S98 keyboard (French layout). It sends images and animations to the keyboard's screen and animates the lights under its keys, over a protocol recovered from the official RK software.

## Commands

Use the project's virtual environment (Python 3.13+). Install with `.\.venv\Scripts\python.exe -m pip install -e ".[dev]"`.

```powershell
.\.venv\Scripts\python.exe -m pytest -n 4                                      # all tests (about 1 minute)
.\.venv\Scripts\python.exe -m pytest tests/protocol/test_packets.py -k ack     # one file, filtered by name
.\.venv\Scripts\python.exe -m pre_commit run --all-files                       # Ruff lint and format, detect-secrets
.\.venv\Scripts\python.exe -m rk_gifboard --simulation                         # window with a fake keyboard
.\.venv\Scripts\python.exe -m rk_gifboard status                               # read-only keyboard status
.\.venv\Scripts\python.exe -m rk_gifboard send-test                            # simulated send
powershell -ExecutionPolicy Bypass -File packaging\build.ps1                   # dist\RK GifBoard\RK GifBoard.exe
```

`packaging\make_release.py`, run after the build, gathers the licenses and creates the ZIP file. The build refuses to run while the built program is open; pass `-Dist <folder>` to build elsewhere.

## Real keyboard safety

- Never send anything to the real keyboard (`send-test --real`, a send from the non-simulated window, or a script of your own) unless the user has agreed to that exact send. Screen sends probably wear flash memory and replace an animation that cannot be read back.
- One screen send is one user click: never periodic, automatic or resumed. Live lighting is different: it is not saved in the keyboard, so it may retry by itself.
- Every report goes through an allowlist: `check_report` in `protocol/transport.py` (cable: commands `08`, `0B`, `0C`, `0D`) and `check_wireless_report` in `protocol/wireless.py` (receiver: `88`, plus fixed forms of `05` and `07`). Do not go around or loosen these. Commands that save lighting (`04`, `06`, `0A`), report `05`, and anything about firmware or the bootloader are deliberately excluded.
- Never run `DeviceDriver.exe` (the RK software) or `Update.exe`. The application refuses to write while `DeviceDriver.exe` is open.
- `tests/conftest.py` blocks real HID access, key listening, Credential Manager and network access in every test. Use `FakeTransport` or `LatestTransport`.

## Reverse engineering with REA

This project uses **REA** (the `rea` MCP server, `mcp__rea__*` tools, and the `reverse-engineer-anything` skill) to reverse engineer features of the RK software and understand how the keyboard works. Use it when a task needs protocol or device behaviour that the code and `docs/` do not already explain.

- Check `docs/` first: findings already recorded include the screen protocol (`conception.md`), cable lighting (`conception-eclairage.md`), the 2.4 GHz receiver and the abandoned battery reading (`conception-eclairage-2.md`).
- The main target is `DeviceDriver.exe`; the documented analysis is of version 1.0.6.8 (SHA-256 in `docs/conception.md`), so check the version before reusing function addresses. The RK software's `Dev/0241/KB.ini` describes this keyboard: screen, limits and LED numbers.
- Analyse statically: the rule against running the RK software still applies.
- What static analysis shows is a hypothesis until it is tried on the keyboard. Record findings in `docs/`, saying whether each was deduced or confirmed on the device.

## Architecture

**Layers.** `protocol/` holds pure packet builders (`packets.py`), device discovery, transports and the upload session. `media/`, `themes/`, `providers/` and `library/` all produce or store `Animation` objects (`media/animation.py`). `ui/` connects everything. `ui/app.py:create_window` is the composition root: it injects either the real or the simulated device functions, so simulation follows the same code paths.

**Screen sends.** `UploadController` runs one `UploadSession` per click in a non-daemon thread: start packet, 215 packets per frame each waiting for an acknowledgement, then an end or cancel packet. After the end packet, cancel is never sent. A USB failure stops the send with no resume. The screen is 320×172 RGB565, with at most 60 frames and at least 180 ms per frame.

**Lighting.** `LightingEngine` owns a thread that alone opens, writes and closes the keyboard for lighting. Each frame, `lighting/settings.py:render` turns `LightSettings`, a phase and recent key strikes into one colour per key, in the order of `layout.KEYS`; a `LightOutput` (`lighting/output.py`) sends them by cable or by receiver. The cable is always preferred. The receiver is much slower, so it reduces colours, skips unchanged frames and pauses when the PC is idle. The interface preview shares the same `Phase` and `Ripples`.

**Sharing the keyboard.** Before a screen send or a clock update, `UploadController` calls `LightingController.release`, and always calls `resume` afterwards, even on failure. The engine announces states from its own thread through queued Qt signals; it must never wait for the UI, and `on_state` must not call `stop`, `release` or `close`. Named Windows locks (`reserve` in `transport.py`) also keep two copies of the program from writing at once.

**Reactive effect and privacy.** `key_listener.py` uses Raw Input, only for the S98 and its receiver, and only while the reactive effect is actually lighting the keyboard. Only a key's position leaves that file. Never log or store a key, code, position or count, nor the text of an error there, which could contain one.

**Background work.** Media, search and download work stays off the UI thread, usually through `LatestTask` (`ui/tasks.py`), which keeps only the newest request.

**Data.** Files live in `%LOCALAPPDATA%\RK GifBoard`; simulation uses separate history, lighting and last-sent files there but shares the settings and the library. API keys are stored only through `keyring`. Online GIFs are saved as links, never as copies, because of the providers' terms.

## Conventions

- Interface text, comments, docstrings, test messages and the design docs are in French; identifiers, the README and commit messages (`feat:`, `fix:`, `docs:`...) are in English. Messages shared by the window and the command line are in `messages.py`.
- Effects must not flash the whole keyboard more than 3 times per second, even at maximum settings.
- The `docs/conception*.md` files record design decisions, measurements and their reasons; read the relevant one before changing the protocol or lighting timings. The `docs/plan-*.md` files are completed, historical plans.
