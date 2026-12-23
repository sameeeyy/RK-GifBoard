# RGB Lighting v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an « Éclairage » page to RK GifBoard that animates the S98's key lights live over USB, with six effects, presets and background running.

**Architecture:** Pure effect functions turn a phase and settings into one colour per key. A plain-Python engine thread sends them at 25 images/s through the existing HID transport and releases the keyboard whenever the screen upload needs it. The Qt page draws the same colours.

**Tech Stack:** Python 3.13, PySide6, hidapi. No new dependency.

**Spec:** [conception-eclairage.md](conception-eclairage.md)

## Global Constraints

- Packet: `09 08 00 00 01 00 7A 01`, then 126 LEDs × 3 bytes in **G, R, B** order, zero-padded to 520.
- 25 images/s; at least 18 ms between the end of one write and the next; late images are skipped, never queued.
- Lighting only on selection status `ready` (PID `0241`, firmware `7017`).
- Commands `04`, `06`, `0A` and report `05` stay refused by the transport.
- No key capture and no audio capture.
- No whole-keyboard flashing above 3 times per second at any setting.
- Interface text in French; comments in French, as in the existing code.
- Tests never touch the real keyboard. Only the user launches a real send.
- Checks: `.\.venv\Scripts\python.exe -m pytest -n 4` and `.\.venv\Scripts\python.exe -m pre_commit run --all-files`.
- Work on branch `eclairage`. Do not push.

## Review Focus

- Windows shuts down while the window is hidden: the app must quit, not block the shutdown (Task 7).
- The user clicks « Envoyer au clavier » while a light write is in progress: the upload waits for the release and succeeds (Task 6).
- The user turns the light off while it is waiting for an unplugged keyboard: it stops at once and never restarts alone (Task 4).
- `lighting.json` is damaged or names an effect that no longer exists: defaults load and the app opens (Task 5).
- No notification area is available: closing the window quits instead of leaving an unreachable program (Task 7).

---

### Task 1: Packet and transport guard

**Files:** Modify `rk_gifboard/protocol/packets.py`, `rk_gifboard/protocol/transport.py`. Test `tests/protocol/test_packets.py`, `tests/protocol/test_hid_transport.py`.

**Interfaces — Produces:** `CMD_LIGHT = 0x08`, `LED_COUNT = 126`, `lighting_packet(colors: Mapping[int, tuple[int, int, int]]) -> bytes` (LED number → RGB); `LatestTransport` in `transport.py`, with `last: bytes | None`, `count: int`, `closed: bool`.

- [ ] **Step 1: Failing tests**

```python
def test_lighting_packet_matches_the_real_trial():
    report = lighting_packet({0: (1, 2, 3), 112: (4, 5, 6)})
    assert len(report) == 520
    assert report[:11] == bytes.fromhex("0908000001007a01020103")
    assert report[8 + 336 : 8 + 339] == bytes([5, 4, 6])
    assert not any(report[386:])

@pytest.mark.parametrize("colors", [{126: (0, 0, 0)}, {-1: (0, 0, 0)}, {0: (256, 0, 0)}])
def test_lighting_packet_refuses_bad_values(colors):
    with pytest.raises(ValueError):
        lighting_packet(colors)

@pytest.mark.parametrize("position, value", [(2, 1), (3, 1), (4, 2), (5, 1), (6, 0x7B), (519, 1)])
def test_guard_refuses_an_altered_lighting_packet(position, value):
    report = bytearray(lighting_packet({}))
    report[position] = value
    with pytest.raises(ForbiddenReport):
        check_report(bytes(report))

@pytest.mark.parametrize("command", [0x04, 0x06, 0x0A, 0x11, 0x84, 0x88])
def test_guard_refuses_saving_commands(command):
    with pytest.raises(ForbiddenReport):
        check_report(bytes([9, command]).ljust(520, b"\0"))

def test_latest_transport_keeps_only_the_last_report():
    transport = LatestTransport()
    for red in range(3):
        transport.send(lighting_packet({0: (red, 0, 0)}))
    assert transport.count == 3 and transport.last == lighting_packet({0: (2, 0, 0)})
```

- [ ] **Step 2:** Run both files; expect import errors.
- [ ] **Step 3:** Implement. `LatestTransport.send` calls `check_report`; `read` returns `None`; nothing sleeps.
- [ ] **Step 4:** Run the full suite; expect PASS.
- [ ] **Step 5:** Commit `feat: add the live lighting packet`.

### Task 2: Key layout

**Files:** Create `rk_gifboard/lighting/__init__.py`, `rk_gifboard/lighting/layout.py`. Test `tests/lighting/test_layout.py`.

**Interfaces — Produces:** `Key(led: int, x: float, y: float, width: float, height: float, outline: tuple[tuple[float, float], ...] = ())`, frozen, in the pixel units of `KB.ini`; properties `cx`, `cy`: centre scaled to 0–1 across all keys on each axis; `KEYS: tuple[Key, ...]`; `BOARD: tuple[float, float, float, float]` (left, top, right, bottom of all keys).

- [ ] **Step 1: Failing tests**

```python
def test_keys():
    leds = [key.led for key in KEYS]
    assert len(leds) == len(set(leds)) == 99
    assert min(leds) == 0 and max(leds) == 112
    assert all(0 <= key.cx <= 1 and 0 <= key.cy <= 1 for key in KEYS)

def test_known_places():
    by_led = {key.led: key for key in KEYS}
    assert by_led[0].cx == 0 and by_led[0].cy == 0      # Échap
    assert by_led[112].cx > 0.98                         # Entrée du pavé numérique
    assert by_led[35].width == max(key.width for key in KEYS)  # Espace
    assert len(by_led[81].outline) == 6                  # Entrée en L
```

- [ ] **Step 2:** Run; expect import error.
- [ ] **Step 3:** Copy the 99 `K…` rectangles with non-zero coordinates from the `[KEY]` section of `C:\Program Files (x86)\RK Keyboard Software\Dev\0241\KB.ini` into a literal table. The outline of LED 81 comes from `UnRectKey`, without its repeated points. The app never reads that file.
- [ ] **Step 4:** Run; expect PASS. **Step 5:** Commit `feat: add the S98 key layout`.

### Task 3: Settings and six effects

**Files:** Create `rk_gifboard/lighting/settings.py`, `rk_gifboard/lighting/effects/{__init__,base,aurora,waves,rain,fire,plasma,breathing}.py`. Test `tests/lighting/test_effects.py`.

**Interfaces — Consumes:** `KEYS`. **Produces:**
- `LightSettings(effect: str, colors: tuple[Color, ...], speed: int = 50, direction: str = "right", brightness: int = 80)`, frozen; `ValueError` outside 1–4 colours, speed 1–100, brightness 0–100, direction in `right left up down`, or an unknown effect.
- `Effect` protocol: `id`, `name`, `colors` (defaults), `uses_direction: bool`, `draw(phase: float, colors, direction) -> list[Color]` in `KEYS` order.
- `EFFECTS: dict[str, Effect]`, order `aurora waves rain fire plasma breathing`, names `Aurore Vagues Pluie Feu Plasma Respiration`.
- `render(settings: LightSettings, phase: float) -> list[Color]`: `draw`, then brightness.
- `Phase(clock=time.monotonic)`: thread-safe `now() -> float`, `set_speed(speed: int)`. Phase advances by elapsed seconds × `0.25 * 8 ** ((speed - 1) / 99)`, so a speed change never makes the image jump.

- [ ] **Step 1: Failing tests**, each parametrized on every effect unless stated:

```python
def test_same_phase_gives_same_colors(effect): ...      # two calls at 12.34 are equal
def test_colors_are_valid(effect): ...                  # 99 tuples of int 0..255, for 1 and 4 colours, phases 0, 0.5, 1e5
def test_effect_moves(effect): ...                      # render at 0 and 1.0 differ
def test_brightness(effect): ...                        # 0 gives only black; 40 never exceeds 102
def test_direction_matters_only_when_announced(effect): # left != right at phase 1.3 exactly when uses_direction
def test_no_fast_flashing(effect):
    # speed 100, 10 s sampled at 25 images/s, white and black as colours:
    # rises of at least 0.2 in the mean brightness (0..1) of all keys: at most 30
def test_speed_change_is_continuous():                  # fake clock: now() is equal just before and after set_speed
def test_render_is_cheap():                             # 250 renders of each effect in under 1 s
def test_settings_refuse_bad_values(): ...              # one case per rule above
```

- [ ] **Step 2:** Run; expect import error.
- [ ] **Step 3:** Implement. Waves, rain and aurora use the direction. Rain and fire take their randomness from a hash of the column and the whole part of the phase, never from `random` state. One colour given: vary its brightness.
- [ ] **Step 4:** Run; expect PASS. **Step 5:** Commit `feat: add six lighting effects`.

### Task 4: Engine

**Files:** Create `rk_gifboard/lighting/engine.py`. Test `tests/lighting/test_engine.py`.

**Interfaces — Consumes:** `lighting_packet`, `render`, `Phase`, `KEYS`, `Selection`, `Transport`, `DeviceGone`. **Produces:**

```python
class LightingEngine:
    def __init__(self, device_source: Callable[[], Selection], transport_factory: Callable[[DeviceInfo], Transport],
                 on_state: Callable[[str, str], None], phase: Phase, clock=time.monotonic, retry_s: float = 2.0): ...
    def start(self, settings: LightSettings) -> None
    def update(self, settings: LightSettings) -> None
    def stop(self) -> None                            # returns once the keyboard is closed
    def set_rk_running(self, running: bool) -> None
    def release(self, timeout_s: float = 2.0) -> bool # True once the keyboard is closed; stays paused
    def resume(self) -> None                          # first image at least 1 s later
    def close(self) -> None                           # stop and join the thread
```

States passed to `on_state(state, reason)`, from the engine thread and only on change: `off`, `on`, `waiting` (reason: a `Selection.status`, `rk_running` or `open`), `paused`.

- [ ] **Step 1: Failing tests** with `LatestTransport`, `retry_s=0.02`:

```python
def test_sends_and_stops(): ...               # state on, count grows; stop closes the transport and count freezes
def test_update_changes_the_next_image(): ...
def test_waits_then_recovers_from_unplugging(): # send raises DeviceGone: waiting, transport closed, then a new one opens
def test_stop_while_waiting_never_restarts(): ...
def test_rk_software_pauses_and_resumes(): ...
def test_only_the_known_firmware(): ...       # unknown_version: waiting, factory never called
def test_release_closes_and_resume_reopens(): # release() is True and closed is True; nothing sent until resume
def test_release_when_off_is_immediate(): ... # True; resume does not turn the light on
def test_slow_keyboard_never_queues(): ...    # send takes 100 ms: gaps stay >= 18 ms, no burst afterwards
def test_unexpected_error_is_logged_and_closes(): # factory raises RuntimeError: state off, thread still answers start
def test_close_leaves_no_thread(): ...
```

- [ ] **Step 2:** Run; expect import error.
- [ ] **Step 3:** Implement one thread, started by the first `start`, driven by a `threading.Condition`. That thread alone opens, writes and closes the transport. Next image time: `max(end_of_write + 0.018, previous_start + 0.04)`.
- [ ] **Step 4:** Run 20 times (`for ($i=0; $i -lt 20; $i++) { … }`); expect PASS each time. **Step 5:** Commit `feat: add the lighting engine`.

### Task 5: Saved settings and page

**Files:** Create `rk_gifboard/lighting/store.py`, `rk_gifboard/ui/keyboard_view.py`, `rk_gifboard/ui/lighting_panel.py`. Modify `rk_gifboard/messages.py`. Test `tests/lighting/test_store.py`, `tests/ui/test_lighting_panel.py`.

**Interfaces — Consumes:** Tasks 2–4. **Produces:**
- `LightingState(current: LightSettings, presets: dict[str, LightSettings], restore: bool, tray_explained: bool)`; `LightingStore(path: Path)` with `load() -> LightingState` and `save(state) -> None` (temporary file, then `os.replace`).
- `KeyboardView(QWidget)` with `show_colors(colors: list[Color])`.
- `LightingPanel(store: LightingStore, phase: Phase, ask_name, choose_color)` with signals `switched(bool)`, `changed(object)`; methods `settings() -> LightSettings`, `set_state(state: str, reason: str)`, `is_on() -> bool`, `set_on(on: bool)`.
- `messages.LIGHTING: dict[str, str]`, one French sentence per waiting reason, plus `paused`: « En pause pendant l'envoi à l'écran. »

- [ ] **Step 1: Failing tests**

```python
def test_round_trip(tmp_path): ...
@pytest.mark.parametrize("text", ["", "{", "[]", '{"current": {"effect": "disparu"}}'])
def test_damaged_file_gives_defaults(tmp_path, text): ...   # effect aurora, no preset, restore False
def test_one_bad_preset_does_not_lose_the_others(tmp_path): ...

def test_each_effect_keeps_its_own_colors(panel): ...       # change waves, go to fire and back
def test_direction_is_disabled_when_unused(panel): ...
def test_color_count_stays_between_1_and_4(panel): ...
def test_preset_saved_applied_deleted(panel): ...           # same name replaces; empty name saves nothing
def test_every_waiting_reason_has_a_text(): ...             # all Selection statuses except ready, rk_running, open
def test_preview_runs_only_when_visible(panel, qtbot): ...  # hidden: timer stopped
def test_preview_without_keyboard(panel, qtbot): ...        # light off: colours still change
```

- [ ] **Step 2:** Run; expect import error.
- [ ] **Step 3:** Implement the layout of the spec's sketch with the existing `style` colours. The preview timer runs at 40 ms and calls `render(settings, phase.now())`. Every control has a visible label or an accessible name. Settings are saved 500 ms after the last change.
- [ ] **Step 4:** Run; expect PASS. The visual check comes in Task 6, once the page is reachable.
- [ ] **Step 5:** Commit `feat: add the lighting page`.

### Task 6: Window integration and keyboard sharing

**Files:** Modify `rk_gifboard/ui/upload_controller.py`, `rk_gifboard/ui/main_window.py`, `rk_gifboard/ui/app.py`, `rk_gifboard/messages.py`. Create `rk_gifboard/ui/lighting_controller.py`. Test `tests/ui/test_upload_controller.py`, `tests/ui/test_main_window.py`, `tests/ui/test_lighting_controller.py`.

**Interfaces — Consumes:** Tasks 4–5. **Produces:**
- `LightingController(QObject)`: owns the engine and re-emits its state as signal `state_changed(str, str)`; `start(settings)`, `update(settings)`, `stop()`, `set_rk_running(bool)`, `release() -> bool`, `resume()`, `close()`.
- `UploadController(..., free_keyboard: Callable[[], bool] = lambda: True, give_back: Callable[[], None] = lambda: None)`. `free_keyboard` runs in `_opened` before the transport factory; `False` refuses with reason `lighting`. `give_back` runs once in `_run` after the transport is closed, whatever the result.
- `MainWindow(..., lighting: LightingController, lighting_store: LightingStore, ...)`.
- `FAILURES["lighting"]`: « L'éclairage n'a pas libéré le clavier. Rien n'a été envoyé. »

- [ ] **Step 1: Failing tests**

```python
@pytest.mark.parametrize("ending", ["done", "rejected", "cancelled", "unplugged"])
def test_keyboard_is_freed_then_given_back(ending): ... # order: free, open, close, give_back; give_back once
def test_upload_refused_when_lighting_does_not_release(): ... # reason lighting, factory never called
def test_upload_during_a_light_write_succeeds(): ...    # one shared fake that raises if opened twice
def test_set_time_also_frees_the_keyboard(): ...
def test_footer_is_hidden_on_the_lighting_page_except_while_sending(): ...
def test_rk_software_state_reaches_the_engine(): ...    # refresh_device calls set_rk_running
def test_light_restarts_at_launch_only_if_ticked(): ...
```

- [ ] **Step 2:** Run; expect failures.
- [ ] **Step 3:** Implement. Navigation entry `("lighting", "Éclairage", …)` comes last. In simulation, lighting uses `LatestTransport` and `lighting-simulation.json`; otherwise `lighting.json` in `data_folder()`.
- [ ] **Step 4:** Full suite; expect PASS. Screenshot of the simulated page at 1000×740 and 1140×820: nothing cut off. **Step 5:** Commit `feat: share the keyboard between screen and lighting`.

### Task 7: Background running

**Files:** Create `rk_gifboard/ui/tray.py`, `rk_gifboard/ui/single_window.py`. Modify `rk_gifboard/ui/main_window.py`, `rk_gifboard/ui/app.py`. Test `tests/ui/test_tray.py`, `tests/ui/test_single_window.py`, `tests/ui/test_main_window.py`.

**Interfaces — Produces:**
- `Tray(QObject)`: signals `open_wanted`, `switch_wanted`, `quit_wanted`; `available() -> bool`, `set_on(bool)`, `explain()`. Menu: « Ouvrir RK GifBoard », « Allumer l'éclairage » or « Éteindre l'éclairage », « Quitter ».
- `SingleWindow(name: str)`: `claim(file: str | None) -> bool` (False: another one runs and was asked to show itself and open that file), signal `show_wanted(str)` with the file or an empty text. Uses `QLocalServer`; names `RK GifBoard` and `RK GifBoard simulation`.
- `MainWindow.quit()`: closes for good, with today's question if an upload is running.

- [ ] **Step 1: Failing tests**

```python
def test_close_hides_while_the_light_is_on(): ...       # explanation shown once, then remembered in the store
def test_close_quits_when_the_light_is_off(): ...
def test_close_quits_without_a_notification_area(): ... # light on, available() False
def test_tray_quit_stops_the_engine(): ...              # no engine thread left
def test_quit_during_upload_asks_first(): ...
def test_windows_shutdown_is_not_blocked(): ...         # commitDataRequest, light on: closeEvent accepted
def test_second_launch_shows_the_first_window(): ...
def test_file_dropped_on_the_icon_opens_in_the_first_window(): ...
def test_stale_server_name_is_recovered(): ...          # leftover name after a crash: claim() is True
```

- [ ] **Step 2:** Run; expect failures.
- [ ] **Step 3:** Implement with `setQuitOnLastWindowClosed(False)` and an explicit `QApplication.quit()` once a close is accepted.
- [ ] **Step 4:** Full suite; expect PASS. **Step 5:** Commit `feat: keep the lighting running in the background`.

### Task 8: Real trial, documentation, program

**Files:** Modify `README.md`, `docs/conception.md`, `docs/conception-eclairage.md`, `pyproject.toml` (version `1.1.0`). Delete `.superpowers/test_rvb.py` (untracked).

- [ ] **Step 1:** Measure the simulation for 60 s with each effect, visible and hidden: under 5 % of one core. Record the figures.
- [ ] **Step 2:** Ask the user to run the app for the real trial. **Stop until they answer.** Checklist: each effect, typing during the animation, window closed for 30 minutes, one single-image upload in the middle, cable unplugged and replugged, PC sleep and wake, quit.
- [ ] **Step 3:** Record the results in `conception-eclairage.md`. Any failure goes back to its task.
- [ ] **Step 4:** README: lighting page, USB only, app must stay open, RK software closed; remove « lighting » from the sentence on what stays in the RK software. `conception.md`: list command `08` and link the lighting document.
- [ ] **Step 5:** Run both checks, then `powershell -ExecutionPolicy Bypass -File packaging\build.ps1`; open the built program with `--simulation` and check the lighting page.
- [ ] **Step 6:** Commit `docs: describe the lighting page`. Do not push or publish without the user's request.
