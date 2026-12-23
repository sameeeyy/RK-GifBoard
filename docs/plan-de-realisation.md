# RK Studio Implementation Plan

> Historical document: RK Studio is now called RK GifBoard, and the `rk_studio` package is now `rk_gifboard`.

> Document historique : ce plan est réalisé. Le prototype `rk_s98_daemon` qu'il cite a été supprimé ; il reste
> visible dans le premier commit Git.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Windows app that creates, previews and sends images and animations to the RK S98 screen, including GIFs found online.

**Architecture:** New package `rk_studio/` beside the prototype `rk_s98_daemon/`. Pure packet builders feed an `UploadSession` that talks to a `Transport` (real or fake). Media, themes, providers and library produce `Animation` objects; the PySide6 UI connects them and never sees protocol bytes.

**Tech Stack:** Python 3.13, PySide6, Pillow, PyAV, hidapi, httpx, keyring, psutil, pytest, pytest-qt, PyInstaller.

**Spec:** [conception.md](conception.md) (read it first, in full)

## Global Constraints

- UI text in French; dark theme.
- Device: VID `0x258A`, PID `0x0241`, usage page `0xFF02`, usage `0x0002`, feature report 520 bytes, input report 8 bytes, report ID `0x09`. Known firmware `0x7017`; any other version: warn and ask.
- Only command bytes `0x0B`, `0x0C`, `0x0D` may leave the program. Never report `0x05`. No firmware or bootloader code. Never run `Update.exe` or `DeviceDriver.exe`.
- Screen 320x172, RGB565 high byte first, at most 60 frames, 180 ms minimum per frame, delay at most 65535 ms.
- One upload = one user click. No periodic, automatic or resumed upload.
- **No test, script or agent sends anything to the real keyboard before the user says yes in chat to that exact send (Task 4).** Automated tests use `FakeTransport` only. Do not run the prototype's `run.py`.
- API keys only through `keyring`; never in files, logs, error messages or Git. The user types them in the app.
- `ui/` and `media/` do not import `protocol.packets`.
- All media and download work runs off the UI thread.

## Review Focus

- Keyboard unplugged in the middle of a frame: stop, clear message, no end-success packet, no automatic resume (Task 2).
- Late acknowledgement from an earlier upload still queued: must not count for the new packet (Task 2).
- GIF with transparency or partial frames (disposal modes): frames fully composed, no black holes (Task 5).
- GIF frames with 0 or 10 ms delay: treated as 100 ms, never division by zero (Task 5).
- Provider returns an expired key, a rate limit, or HTML instead of a GIF: specific French message, app stays usable (Task 7).

## File Structure

- `rk_studio/protocol/packets.py`: packet builders and acknowledgement parsing, pure.
- `rk_studio/protocol/transport.py`: `Transport` protocol, `HidTransport`, `FakeTransport`, discovery.
- `rk_studio/protocol/upload.py`: `UploadSession`.
- `rk_studio/cli.py`: `status`, `send-test`.
- `rk_studio/media/animation.py`, `importer.py`, `convert.py`
- `rk_studio/providers/base.py`, `giphy.py`, `klipy.py`, `download.py`
- `rk_studio/themes/`, `rk_studio/library/store.py`, `rk_studio/ui/`
- `tests/` mirrors the package.

---

### Task 1: Packets

**Files:** Create `pyproject.toml`, `rk_studio/protocol/packets.py`, `tests/protocol/test_packets.py`

**Interfaces — Produces:**
- `class AnimState(IntEnum): END_OK=0; START=1; CANCEL=2`
- `animation_packet(state: AnimState, frame_count: int, delay_ms: int) -> bytes`
- `frame_packets(frame_index: int, rgb565: bytes) -> list[bytes]`
- `time_packet(now: datetime, volume: int) -> bytes`
- `@dataclass(frozen=True) class Ack: accepted: bool; packet_index: int`
- `parse_ack(report: bytes) -> Ack | None` (None when it is not an upload acknowledgement)

- [ ] **Step 1:** `git init` if the folder is not a repository (local only, no remote, no push). Commit the existing files as they are, then create `pyproject.toml` with the dependencies above.
- [ ] **Step 2: Write the failing tests**

```python
def test_start_packet():
    p = animation_packet(AnimState.START, 1, 820)
    assert len(p) == 520
    assert p[:13].hex(" ") == "09 0d 00 00 01 00 05 00 40 01 00 34 03"
    assert not any(p[13:])


def test_end_and_cancel_state_bits():
    assert animation_packet(AnimState.END_OK, 1, 1000)[8:13].hex(" ") == "00 01 00 e8 03"
    assert animation_packet(AnimState.CANCEL, 1, 1000)[8] == 0x80


def test_frame_packets():
    ps = frame_packets(3, bytes(range(256)) * 430)  # 110080 bytes
    assert len(ps) == 215 and all(len(p) == 520 for p in ps)
    assert ps[214][:8].hex(" ") == "09 0c 00 03 d6 00 00 02"
    assert ps[0][8:] == bytes(range(256)) * 2


def test_time_packet():
    p = time_packet(datetime(2026, 12, 23, 14, 5, 9), volume=40)
    assert p[:22].hex(" ") == "09 0b 00 00 01 00 0e 00 28 00 00 ea 07 0c 17 0e 05 09 03 00 00 00"


def test_ack():
    assert parse_ack(bytes([9, 0x0A, 6, 1, 214, 0, 0, 0])) == Ack(True, 214)
    assert parse_ack(bytes([9, 0x0A, 6, 0, 5, 0, 0, 0])) == Ack(False, 5)
    assert parse_ack(bytes([9, 0x0A, 2, 1, 5, 0, 0, 0])) is None
```

- [ ] **Step 3:** Add `ValueError` tests: frame count 0 and 61, frame index 60, delay -1 and 65536, frame data not exactly 110080 bytes, volume 101.
- [ ] **Step 4:** Run `pytest tests/protocol/test_packets.py -v`; expected: import failure.
- [ ] **Step 5:** Implement. Weekday is Windows style: Sunday = 0.
- [ ] **Step 6:** Tests pass. Commit `feat: add S98 screen packets`.

### Task 2: Upload session and fake keyboard

**Files:** Create `rk_studio/protocol/transport.py`, `upload.py`, `tests/protocol/test_upload.py`

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `class Transport(Protocol): send(self, report: bytes) -> None; read(self, timeout_ms: int) -> bytes | None; drain(self) -> None; close(self) -> None`
  - `class DeviceGone(Exception)`, `class ForbiddenReport(Exception)`, `class UploadFailed(Exception)` (`.reason`: `"timeout" | "rejected" | "unplugged"`)
  - `check_report(report: bytes) -> None`, called by every transport's `send`
  - `FakeTransport(script=None)` recording `.sent: list[bytes]`; the script can accept, reject, stay silent, answer a wrong index, queue a stale acknowledgement, or raise `DeviceGone` at packet N
  - `UploadSession(transport, sleep=time.sleep).run(frames: list[bytes], delay_ms: int, on_progress: Callable[[int, int], None], cancelled: Callable[[], bool]) -> Literal["done", "cancelled"]`

- [ ] **Step 1: Write the failing tests**
  - `test_success_sequence`: 2 frames, delay 1000: 432 reports; first is START with delay 820; last is END_OK with delay 1000; progress ends at `(430, 430)`; sleeps in ms include 25 then 120 at the start, 50 before the end, 500 last.
  - `test_short_delay_starts_at_zero`: delay 180 gives START delay 0.
  - `test_cancel_midway`: last report has `[8] == 0x80`; result `"cancelled"`; no END_OK sent.
  - `test_rejected_packet_retried_three_times`: one initial send plus 3 retries, then CANCEL, then `UploadFailed("rejected")`.
  - `test_wrong_index_is_a_rejection`, `test_silence_times_out` (8000 ms, then CANCEL and `UploadFailed("timeout")`).
  - `test_unplug_mid_frame`: `UploadFailed("unplugged")`, nothing sent afterwards.
  - `test_stale_ack_ignored`: queue drained before START; stale acknowledgement not accepted.
  - `test_start_refused_sends_no_frame`.
  - `test_forbidden_reports`: `check_report` raises for report ID 5, command `0x82`, command 0, length 519.
- [ ] **Step 2:** Run; expected: fail. Implement. A START not acknowledged is retried 3 times, 200 ms apart, as RK does.
- [ ] **Step 3:** Tests pass in under 5 s (injected `sleep`). Commit `feat: add bounded screen upload session`.

### Task 3: Real transport and command line

**Files:** Create `rk_studio/protocol/discovery.py`, `HidTransport` in `transport.py`, `rk_studio/cli.py`, `tests/protocol/test_discovery.py`, `tests/test_cli.py`

**Interfaces — Produces:**
- `@dataclass(frozen=True) class DeviceInfo: path: bytes; pid: int; version: int; usage_page: int; usage: int; feature_len: int; input_len: int`
- `select_device(found: list[DeviceInfo]) -> Selection` with `status: Literal["ready", "unknown_version", "wireless_only", "absent", "unsupported"]` and `device: DeviceInfo | None`
- `list_devices() -> list[DeviceInfo]`, `rk_software_running() -> bool`
- `HidTransport(device: DeviceInfo)` implementing `Transport`

- [ ] **Step 1:** Failing tests for `select_device`: exact match is `ready`; version `0x7018` is `unknown_version`; only PID `0x0150` is `wireless_only`; empty is `absent`; PID `0x01AF`, or `0x0241` with feature length 1032 only, is `unsupported`.
- [ ] **Step 2:** Implement. Enumeration and `HidP_GetCaps` reuse the ctypes code of `rk_s98_daemon/protocol/hid_transport.py`; list with access 0 (no read or write). I/O through hidapi with real read timeouts.
- [ ] **Step 3:** Failing CLI tests with injected devices and transport: `status` prints the state in French and sends nothing; `send-test` simulates by default; `send-test --real` requires typing `ENVOYER`, refuses if RK software runs, if status is not `ready`, or if input is not a terminal.
- [ ] **Step 4:** Implement. The `send-test` image: dark background, white "RK Studio", and three labelled squares, red, green, blue. Save it as `test-image.png` so the user can compare.
- [ ] **Step 5:** All tests pass. Run `python -m rk_studio status` (read-only). Commit `feat: detect the S98 and add a guarded test send`.

### Task 4: First real send — STOP, the user decides

- [ ] **Step 1:** Show the user `test-image.png`. Say in plain French: one image will replace the current GIF, which cannot be read back; risk is low but not zero; RK software must be closed; keep the cable plugged in. Ask for a clear yes. **Do nothing on the keyboard without it.**
- [ ] **Step 2:** After the yes, ask the user to run `python -m rk_studio send-test --real` in their own terminal and type `ENVOYER`.
- [ ] **Step 3:** Ask what the screen shows: right colours, right way up, keys still work, custom image menu needed or not.
- [ ] **Step 4:** Ask again before 2 frames, then before 60 frames (`--frames N`). Note duration, and behaviour after a cancel only if the user agrees to try it.
- [ ] **Step 5:** On any deviation, stop and diagnose offline. Otherwise record results in the spec under "À confirmer sur le clavier" and commit. **Tasks 5 to 9 start only after a success.**

### Task 5: Media

**Files:** Create `rk_studio/media/animation.py`, `importer.py`, `convert.py`, `tests/media/`

**Interfaces — Produces:**
- `@dataclass(frozen=True) class Frame: image: Image.Image; duration_ms: int`
- `@dataclass(frozen=True) class Animation: frames: tuple[Frame, ...]; name: str`
- `load_media(path: Path) -> Animation`; `class MediaError(Exception)` with a French message
- `@dataclass(frozen=True) class Edit: crop: tuple[float, float, float, float]; start_ms: int; end_ms: int | None; speed: float; text: TextLayer | None`
- `render(animation: Animation, edit: Edit) -> RenderedClip` with `images: tuple[Image.Image, ...]`, `delay_ms: int`, `dropped: int`
- `to_rgb565(image: Image.Image) -> bytes`; `from_rgb565(data: bytes) -> Image.Image` for the preview

- [ ] **Step 1: Write the failing tests**
  - Red, green, blue pixels give `f8 00`, `07 e0`, `00 1f`; any size other than 320x172 raises `ValueError`.
  - 100 frames of 50 ms (5000 ms) give 27 images and `delay_ms == 185`: `n = min(60, total // 180)`, at least 1, evenly sampled in time, `delay = round(total / n)`.
  - 20 s source gives 60 images, delay 333. One still image gives 1 image.
  - A partial-frame transparent GIF generated by the test is fully composed; delays 0 and 10 ms become 100 ms.
  - Video longer than 60 s, images above 40 megapixels, corrupt and empty files raise `MediaError`.
  - Crop keeps the 320:172 ratio; default crop is centred and fills the screen.
- [ ] **Step 2:** Implement with Pillow and PyAV; decode video lazily and keep only sampled frames.
- [ ] **Step 3:** Tests pass. Commit `feat: import and convert media`.

### Task 6: Main window

**Files:** Create `rk_studio/ui/app.py`, `main_window.py`, `preview.py`, `editor.py`, `upload_controller.py`, `tests/ui/`

**Interfaces:**
- Consumes: `load_media`, `render`, `select_device`, `UploadSession`.
- Produces: `MainWindow.open_animation(animation: Animation) -> None`; `UploadController(device_source, transport_factory)` with signals `progress(int, int)`, `finished(str)`, `failed(str)`.

- [ ] **Step 1:** Use the frontend-design skill for the look; layout as in the spec's sketch. Show the user a screenshot before going on to Task 7.
- [ ] **Step 2:** Failing pytest-qt tests with `FakeTransport`: "Envoyer" disabled with the reason for each `Selection.status` other than `ready`; `unknown_version` asks for confirmation; one click makes one upload; second click during upload does nothing; cancel works; identical content asks for confirmation; counter increases only on success; closing the window during upload asks, then cancels cleanly.
- [ ] **Step 3:** Implement: drag and drop, crop and zoom, trim, speed, text, colours; preview uses `from_rgb565` and the real delay. "Mettre à l'heure" button sends one `time_packet`.
- [ ] **Step 4:** Tests pass. Commit `feat: add RK Studio window`.

### Task 7: Online GIFs

**Files:** Create `rk_studio/providers/`, `rk_studio/ui/gif_search.py`, `rk_studio/ui/settings.py`, `tests/providers/`

**Interfaces — Produces:**
- `@dataclass(frozen=True) class GifResult: id: str; title: str; preview_url: str; gif_url: str; page_url: str | None; width: int; height: int`
- `@dataclass(frozen=True) class GifPage: items: tuple[GifResult, ...]; next_cursor: str | None`
- `class GifProvider(Protocol): name: str; attribution: str; search(self, query: str, cursor: str | None) -> GifPage; trending(self, cursor: str | None) -> GifPage`
- `class ProviderError(Exception)` with `.kind`: `"bad_key" | "rate_limited" | "offline" | "invalid_response"`
- `download_gif(url: str, dest: Path, max_bytes: int = 25 * 1024 * 1024) -> Path`

- [ ] **Step 1:** Read the current official GIPHY and KLIPY docs and terms: endpoints, rating values, attribution, caching and saving. Record links and constraints in the spec. If terms forbid saving a GIF in the library, save only its reference and tell the user. If KLIPY returns ads among results, filter or label them as its terms require.
- [ ] **Step 2:** Failing tests with `httpx.MockTransport`, no network: 24 results per page; family rating sent by default; 401 or 403 is `bad_key`; 429 is `rate_limited`; connection error is `offline`; HTML body is `invalid_response`; the key never appears in an exception or log; repeated query in a session makes one call.
- [ ] **Step 3:** Download tests: non-HTTPS refused, including after a redirect; over 25 MB stopped during streaming; content without a `GIF87a` or `GIF89a` signature refused; partial file removed.
- [ ] **Step 4:** Implement providers, then the "GIF en ligne" tab: search on Enter or button, trending on open, attribution visible, choice opens the editor and never uploads.
- [ ] **Step 5:** Settings: provider choice, key field (masked, stored with `keyring`), link to the provider's key page, content filter. No key: explain in plain French how to get one. The user creates the account and types the key.
- [ ] **Step 6:** Tests pass. Commit `feat: search GIFs online`.

### Task 8: Themes and library

**Files:** Create `rk_studio/themes/`, `rk_studio/library/store.py`, their UI panels and tests

**Interfaces — Produces:**
- `class Theme(Protocol): id: str; name: str; render(self, colors: tuple[str, str], text: str) -> Animation`
- `LibraryStore(root: Path).save(name: str, animation: Animation, edit: Edit) -> str`, `.load(id: str)`, `.list()`, `.delete(id: str)`

- [ ] **Step 1:** Failing tests: each theme gives 320x172 frames, at most 60, 180 ms each or more, and the first and last frames join smoothly (mean difference no larger than twice the average step); library round trip; a corrupt entry is skipped with a warning; interrupted save leaves no half entry; delete goes to the recycle bin.
- [ ] **Step 2:** Implement four slow themes: dégradé aurora, vagues, néon pulsé, particules. Data in `%LOCALAPPDATA%\RK Studio`.
- [ ] **Step 3:** Show the user previews of the themes. Tests pass. Commit `feat: add themes and library`.

### Task 9: Windows build

- [ ] **Step 1:** PyInstaller one-folder build with icon; `README.md` rewritten in plain French, including the limits, and a warning that the old `run.py` loop must not be used.
- [ ] **Step 2:** Start the built app without the keyboard and with it plugged in; check it sends nothing by itself.
- [ ] **Step 3:** Full test run, then commit `build: package RK Studio`.
