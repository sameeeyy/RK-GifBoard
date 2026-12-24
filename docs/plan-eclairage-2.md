# RGB Lighting 1.2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an embedded colour picker, key-by-key painting, a reactive effect and 2.4 GHz wireless lighting to RK GifBoard.

**Architecture:** `LightSettings` stays the single self-contained value the engine renders, extended with a painting and reactive fields. Key hits live in a small thread-safe `Ripples` object shared by the engine and the preview, fed by a Raw Input listener. The engine writes through a `LightOutput`, one implementation per link (cable, receiver).

**Tech Stack:** Python 3.13, PySide6, hidapi, ctypes. No new dependency.

**Spec:** [conception-eclairage-2.md](conception-eclairage-2.md), on top of [conception-eclairage.md](conception-eclairage.md)

## Global Constraints

- Tests and agents never open or write to the real keyboard or receiver, and never register the real key listener outside a test double. Only the user launches a real send. Do not run `.superpowers/test_*.py --real`.
- Typing privacy: a pressed key becomes a position in `KEYS` inside the listener and nothing else leaves it. No key, scan code, position or count of keys in any log line, file, exception text or network request.
- The listener runs only while the engine state is `on` and the effect is `reactive`. Raw Input only, no keyboard hook, no `RIDEV_NOLEGACY`. Only devices whose name contains `VID_258A`.
- No whole-keyboard flashing above 3 times per second at any setting, fast typing included.
- Wired packets, pacing (25 images/s, 18 ms gap) and firmware check (`7017`) are unchanged. Commands `04`, `06`, `0A` and report `05` stay refused on the cable.
- Receiver: 20-byte report ID `13`; only commands `88`, `05`, `07` pass the guard; 12 ms after each packet; at most 200 data bytes per image; 6 colours for a moving image, 25 for a still one.
- A `lighting.json` written by 1.1 loads with no loss; a damaged field takes its default and the rest is kept.
- The page fits without clipped text or controls in the minimum window (1000 × 740) at 100 % and 150 %.
- Interface text and code comments in French, like the existing code. Every control has an accessible name and a visible focus.
- Checks: `.\.venv\Scripts\python.exe -m pytest -n 4` and `.\.venv\Scripts\python.exe -m pre_commit run --all-files`.
- Work on branch `eclairage`. Do not push.

## Review Focus

- A 1.1 `lighting.json` with presets opens in 1.2: every preset still there and applicable (Task 2).
- The user drags the colour square for several seconds: disk writes and recent colours do not pile up (Task 1).
- A key release is lost (PC locked while a key is held): that key makes waves again afterwards (Task 5).
- The cable is plugged in while lighting runs wirelessly: lighting moves to the cable, and a GIF upload still gets the keyboard (Task 8).
- The keyboard is switched off or asleep in wireless mode: the page says so and lighting starts again alone (Task 8).

---

### Task 1: Embedded colour picker

**Files:** Create `rk_gifboard/ui/widgets.py` (move `Switch`, `TickBox`, `ColorButton`, `_small_button` → `small_button` out of `lighting_panel.py`), `rk_gifboard/ui/color_picker.py`, `rk_gifboard/lighting/palettes.py`. Modify `lighting/store.py`, `ui/lighting_panel.py`, `ui/main_window.py`, `ui/app.py`. Test `tests/ui/test_color_picker.py`, `tests/ui/test_lighting_panel.py`, `tests/lighting/test_store.py`.

**Interfaces — Produces:**
- `ColorPicker(QWidget)`: `color() -> Color`, `set_color(color: Color) -> None` (emits nothing), signals `edited(object)` (live, each change by the user) and `settled(object)` (end of a gesture: mouse release, key press, valid hex entered, recent colour clicked), `set_recent(colors: Sequence[Color]) -> None`.
- `PALETTES: tuple[Palette, ...]` with `Palette(name: str, colors: tuple[Color, ...])`: 8 palettes of 3 or 4 colours, French names.
- `LightingState.recent: tuple[Color, ...]`, newest first, unique, at most `MAX_RECENT = 10`.
- `LightingPanel` loses its `choose_color` parameter, `MainWindow` its `choose_color` parameter and `_ask_color`. Remove the Qt translator in `app.py` only if nothing else needs it.

**Behaviour:**
- One swatch is selected (visibly, not by colour alone); the picker edits it. Changing effect, preset or palette selects the first swatch. « + » appends the selected colour again and selects the new swatch. « − » removes the selected swatch.
- Hue is kept when the colour is grey, black or white, so that dragging through a corner does not reset the bar to red.
- The hex field accepts `#RRGGBB` and `RRGGBB`, any case; an incomplete entry changes nothing and reverts on focus loss.
- Arrows move the square by 1 %, the bar by 1°; Shift multiplies by 10.

- [ ] **Step 1: Failing tests**, with these names and assertions:
  - `test_dragging_the_square_edits_live_and_settles_once`: press, 5 moves, release → `edited` at least 5 times, `settled` once with the last colour.
  - `test_hue_survives_black_and_grey`: `set_color((0, 0, 255))`, drag to the bottom, then back to the top right → `(0, 0, 255)`.
  - `test_every_rgb_colour_is_shown_unchanged`: for a sample of 500 colours, `set_color(c); color() == c`.
  - `test_hex_field` parametrized: `"#12ab34"`, `"12AB34"` → `(18, 171, 52)`; `"#12"`, `"zzzzzz"` → no signal, old colour back.
  - `test_picker_edits_the_selected_swatch_only`, `test_palette_replaces_the_colours`, `test_add_and_remove_follow_the_selection`.
  - `test_recent_colours_come_from_settled_gestures_only`: a long drag adds one entry, a repeated colour moves to the front, the 11th drops the oldest, and they survive a reopen.
  - Store: `test_damaged_recent_colours_are_dropped_one_by_one`.
- [ ] **Step 2: Run them**, expect import or attribute failures.
- [ ] **Step 3: Implement.** Paint the square once per hue and size, not per move. Take 1000 × 740 captures at 100 % and 150 % (offscreen) and read them.
- [ ] **Step 4: Run the full checks**, expect all green.
- [ ] **Step 5: Commit** `feat: choose light colours in the page`.

### Task 2: Painting model

**Files:** Modify `rk_gifboard/lighting/settings.py`, `lighting/store.py`, `lighting/layout.py`. Test `tests/lighting/test_settings.py` (create), `test_store.py`, `test_layout.py`.

**Interfaces — Produces:**
- `settings.py`: `PAINTED = "keys"`; `LightSettings.keys: tuple[Color, ...] = ()`, exactly `len(KEYS)` colours in `KEYS` order when `effect == "keys"`, and required empty otherwise (Task 4 adds one more case); `LightSettings.still: bool` property, true for `"keys"`. `render()` returns the painting, dimmed.
- `layout.py`: `ZONES: dict[str, tuple[str, frozenset[int]]]`, id → (French name, indexes in `KEYS`): `all`, `letters`, `zqsd`, `digits`, `f_row`, `arrows`, `numpad`.
- `store.py`: `LightingState.painting: tuple[Color, ...]` (99 colours, black by default) and `LightingState.brush: Color`, default `(255, 180, 84)`. `default_look("keys")` works.

LED numbers of the zones (AZERTY legends on physical positions): letters `8 14 20 26 32 38 44 50 56 62 / 9 15 21 27 33 39 45 51 57 63 / 10 16 22 28 34 40`; ZQSD `14 9 15 21`; digits `7 13 19 25 31 37 43 49 55 61`; F row `12 18 24 30 36 42 48 54 60 66 72 78`; arrows `88 83 89 95`; numpad `91 97 103 109 92 98 104 110 93 99 105 94 100 106 101 107 112`.

- [ ] **Step 1: Failing tests:** `test_painting_is_rendered_key_by_key_and_dimmed`; `test_painting_must_have_99_valid_colours` (98, 100, a bad colour, a painting with `aurora` → `ValueError`); `test_zones_match_the_led_numbers` (sizes 99, 26, 4, 10, 12, 4, 17); `test_a_1_1_file_loads_unchanged` with a literal 1.1 JSON holding current, two presets, looks and restore; `test_painted_preset_survives_a_reload`; `test_damaged_painting_becomes_black_and_the_rest_is_kept`.
- [ ] **Step 2: Run**, expect failures.
- [ ] **Step 3: Implement.** Missing new fields in a file mean defaults; missing 1.1 fields keep the present rule (entry refused).
- [ ] **Step 4: Full checks green.**
- [ ] **Step 5: Commit** `feat: light settings can hold one colour per key`.

### Task 3: « Mes touches »

**Files:** Modify `rk_gifboard/ui/keyboard_view.py`, `ui/lighting_panel.py`; create `rk_gifboard/ui/paint_tools.py`. Test `tests/ui/test_keyboard_view.py` (create), `tests/ui/test_paint_tools.py`, `tests/ui/test_lighting_panel.py`.

**Interfaces:**
- Consumes: `ColorPicker`, `PAINTED`, `ZONES`, `LightingState.painting/brush`.
- Produces: `KeyboardView.key_at(position: QPointF) -> int | None`; signals `pressed(int)`, `entered(int)` (another key reached with the button held), `released()`; `set_interactive(on: bool)` (cursor and hover outline). `PaintTools(QWidget)`: signals `zone_wanted(str)`, `undo_wanted()`, `erasing: bool`, `set_can_undo(bool)`.

**Behaviour:**
- A fast drag paints every key the segment between two mouse positions crosses, not only the ones where an event landed.
- One stroke or one zone click is one undo step, 50 kept, in memory only. A stroke that changes nothing adds no step. Applying a preset also is one step.
- Zones use the brush colour, or black while the eraser is on.
- In this mode the picker shows and edits the brush; swatches, palettes, speed and direction controls are hidden or disabled, without moving the keyboard drawing. A hint says « Cliquez ou glissez sur les touches pour les colorier ».
- The L-shaped Enter key answers on its real outline.

- [ ] **Step 1: Failing tests:** `test_key_at_finds_every_key_centre_and_nothing_between_blocks`; `test_enter_key_uses_its_outline`; `test_fast_drag_paints_the_keys_crossed` (Tab to P in two events → all of `2 8 14 … 62`); `test_undo_reverts_a_whole_stroke`; `test_eraser_and_zones`; `test_painting_reaches_the_engine_and_the_file`; `test_brush_changes_do_not_change_the_settings`; `test_leaving_and_coming_back_keeps_the_painting`; `test_painted_preset_replaces_the_painting_and_can_be_undone`.
- [ ] **Step 2: Run**, expect failures.
- [ ] **Step 3: Implement**, then captures at 100 % and 150 % read by the implementer.
- [ ] **Step 4: Full checks green.**
- [ ] **Step 5: Commit** `feat: paint the keyboard key by key`.

### Task 4: Reactive rendering

**Files:** Create `rk_gifboard/lighting/reactive.py`. Modify `lighting/settings.py`, `lighting/store.py`, `lighting/engine.py`, and callers of `render`. Test `tests/lighting/test_reactive.py`, `test_settings.py`, `test_store.py`, `test_engine.py`.

**Interfaces — Produces:**
- `Hit(index: int, born: float, number: int)` frozen; `Ripples(phase: Phase)`: `hit(index: int) -> None`, `current() -> tuple[Hit, ...]`, `clear() -> None`. Thread-safe, at most 16 hits, a hit is dropped as soon as its wave is over (also when nobody draws: at the next call of any method).
- `draw_waves(ground: list[Color], hits: Sequence[Hit], phase: float, colors: tuple[Color, ...], size: int) -> list[Color]`, pure.
- `settings.py`: `REACTIVE = "reactive"`; `Layer(effect: str, colors: tuple[Color, ...], direction: str)` frozen, `effect` one of the six ambiences or `"keys"`; `LightSettings.size: int = 50` (1–100); `LightSettings.ground: Layer | None = None` (black), allowed only with `reactive`. `keys` is required when `effect` or `ground.effect` is `"keys"`, empty otherwise. `render(settings, phase, hits=())`.
- `Look` gains `size: int = 50` and `ground: str = "none"` (`"none"`, `"keys"` or an ambience id).
- `LightingEngine(..., phase, ripples, ...)` passes `ripples.current()` to `render`; the ripples are cleared when lighting stops.

**Wave:** distance in the unit of `effects/base.py`, from `POINTS`. The front leaves the key, light is strongest at the front, trails behind it and fades with age. `size` sets the reach: 1 → the struck key and its neighbours, 100 → about the whole width. Colour = `colors[number % len(colors)]`; overlapping waves take the strongest per key, never add up. The struck key lights within the first image.

- [ ] **Step 1: Failing tests:** `test_struck_key_lights_at_once`; `test_wave_travels_outwards_and_ends` (nearer keys peak earlier; after the end the image equals the ground); `test_size_sets_the_reach`; `test_colours_take_turns`; `test_hits_are_forgotten` (after the wave, `current()` is empty and the object's `__dict__` holds no hit); `test_at_most_16_hits`; `test_ground_shows_through` for none, keys and aurora; `test_ground_only_with_reactive`; `test_fast_typing_never_flashes_the_keyboard` (random keys at 15/s for 10 s, speed 100, size 1, 50 and 100, white on black, counted with the existing whole-keyboard flash helper); `test_hit_and_render_from_two_threads`; store round-trip and damage of `size`, `ground`.
- [ ] **Step 2: Run**, expect failures.
- [ ] **Step 3: Implement**; `render` with 16 hits must stay under 2 ms on this PC, measured and reported.
- [ ] **Step 4: Full checks green.**
- [ ] **Step 5: Commit** `feat: draw waves around struck keys`.

### Task 5: Key listener

**Files:** Create `rk_gifboard/key_listener.py`, `rk_gifboard/lighting/scancodes.py`. Test `tests/test_key_listener.py`, `tests/lighting/test_scancodes.py`.

**Interfaces — Produces:**
- `scancodes.py`: `key_index(make_code: int, extended: bool) -> int | None`.
- `key_listener.py`: `KeyListener(on_key: Callable[[int], None])` with `start() -> bool` (false if Windows refuses; logged without key data) and `stop()`, both idempotent and callable from the interface thread; `stop()` returns only when no more `on_key` can happen. `KeyFilter(clock)`: `accept(make_code, flags, device_name) -> int | None`, the pure decision part.

Scan code → LED, plain: `01:0 3B:12 3C:18 3D:24 3E:30 3F:36 40:42 41:48 42:54 43:60 44:66 57:72 58:78 29:1 02:7 03:13 04:19 05:25 06:31 07:37 08:43 09:49 0A:55 0B:61 0C:67 0D:73 0E:79 45:91 37:103 4A:109 0F:2 10:8 11:14 12:20 13:26 14:32 15:38 16:44 17:50 18:56 19:62 1A:68 1B:74 1C:81 47:92 48:98 49:104 4E:110 3A:3 1E:9 1F:15 20:21 21:27 22:33 23:39 24:45 25:51 26:57 27:63 28:69 2B:75 4B:93 4C:99 4D:105 2A:4 56:76 2C:10 2D:16 2E:22 2F:28 30:34 31:40 32:46 33:52 34:58 35:64 36:82 4F:94 50:100 51:106 1D:5 38:17 39:35 52:101 53:107`. With E0: `35:97 1C:112 1D:65 38:53 5B:11 47:85 48:88 49:86 4B:83 4D:95 50:89 51:87 53:84`. The Fn key (LED 59) sends nothing.

**Listener:** one thread, a message-only window, `RegisterRawInputDevices` (page 1, usage 6, `RIDEV_INPUTSINK`), `GetRawInputData` on `WM_INPUT` then `DefWindowProc`; `RIDEV_REMOVE` and window destruction on stop. Device names come from `GetRawInputDeviceInfo` and are cached per handle for one run. Declare every ctypes signature (64-bit handles). Handle 0 (injected input) is ignored.

**Filter:** releases (`RI_KEY_BREAK`) and E1 sequences never produce a key. A repeated press without a release within 1.1 s of the previous one is an auto-repeat and refreshes the delay; after 1.1 s it counts as a new press (lost release). Only currently held keys are remembered, and `stop()` forgets them.

- [ ] **Step 1: Failing tests:** `test_98_keys_have_one_scan_code_each` (all LEDs but 59, no duplicates); `test_numpad_and_arrows_differ_by_the_extended_flag`; filter: press → index, release → None, auto-repeat → None, lost release recovers, other vendor and injected input → None, `2A` with E0 → None; listener with the Windows calls replaced by a double: starts once, stops cleanly, restarts, refusal returns false; `test_nothing_typed_reaches_the_log` (make `on_key` and the decoding raise, then assert that captured log text, tracebacks included, has no scan code, LED or index).
- [ ] **Step 2: Run**, expect failures.
- [ ] **Step 3: Implement.** The real `start()`/`stop()` may be run once by the implementer with an `on_key` that does nothing, to check that Windows accepts the calls and the thread ends. No key data may be printed.
- [ ] **Step 4: Full checks green.**
- [ ] **Step 5: Commit** `feat: listen to key positions through Raw Input`.

### Task 6: Reactive page and wiring

**Files:** Modify `rk_gifboard/ui/lighting_controller.py`, `ui/lighting_panel.py`, `ui/main_window.py`, `ui/app.py`, `messages.py`. Test the matching files in `tests/ui/`.

**Interfaces:**
- Consumes: `KeyListener`, `Ripples`, `Layer`, `Look.size/ground`, `KeyboardView.pressed`.
- Produces: `LightingController(..., listener_factory: Callable[[Callable[[int], None]], KeyListener])`, `controller.ripples`; `LightingPanel(store, phase, ripples, ask_name, confirm)`.

**Behaviour:**
- The controller listens exactly while the last announced state is `on` and the current settings are `reactive`, and stops on every other state, on `stop()`, `release()` and `close()`. `release()` comes from the upload thread: it must not touch Qt or deadlock.
- Reactive controls: swatches and picker as for ambiences, speed, « Taille » slider in place of direction, « Fond » list (Noir, Mes touches, the six ambiences with their own saved look, refreshed whenever the reactive effect is shown).
- Clicking a drawn key sends a wave, light on or off.
- A line under the controls: « Vos touches servent seulement à placer l'onde. Rien n'est enregistré. »
- If the listener cannot start, the page says « Windows refuse la lecture des touches : cliquez sur le clavier dessiné pour voir l'effet. » and lighting goes on.
- In `--simulation` the real listener is used only like in normal running (state `on`, reactive).

- [ ] **Step 1: Failing tests:** `test_listens_only_while_reactive_is_on` over the sequence off → on aurora → reactive → paused → on → waiting → stop → close; `test_release_from_the_upload_thread_stops_listening`; `test_struck_key_reaches_the_preview`; `test_click_makes_a_wave_with_the_light_off`; `test_ground_uses_the_saved_look_of_the_ambience`; `test_reactive_preset_round_trip`; `test_refused_listener_is_explained`; `test_no_listener_left_after_quit` on the main window.
- [ ] **Step 2: Run**, expect failures.
- [ ] **Step 3: Implement**, captures read at 100 % and 150 %.
- [ ] **Step 4: Full checks green.**
- [ ] **Step 5: Commit** `feat: reactive effect in the lighting page`.

### Task 7: Receiver packets and transport

**Files:** Create `rk_gifboard/protocol/wireless.py`. Modify `protocol/discovery.py`, `protocol/transport.py` (share `_reserve`/`_release`). Test `tests/protocol/test_wireless.py`, `test_discovery.py`.

**Interfaces — Produces:**
- `live_packets(colors: Mapping[int, Color], max_colors: int) -> list[bytes]`; `reduce_colors(colors: Mapping[int, Color], max_colors: int) -> dict[int, Color]`; `check_wireless_report(report: bytes) -> None` raising `ForbiddenReport`.
- `WirelessTransport(device: DeviceInfo, open_handle=None, sleep=time.sleep)`: the constructor reserves the receiver, asks `07` (must answer `1`) then `05`, and raises `KeyboardAsleep` (`07` answers `0`, or no valid answer in 3 tries of 1 s) or `NotAnS98`, both subclasses of `DeviceGone`, after closing everything; `send(report)`, `close()`.
- `discovery.select_light_device(found) -> Selection`: same as `select_device`, except that without a cable a receiver with collection `FF02:0002` gives `Selection("ready", receiver)`. `select_device` is unchanged.

Packet (20 bytes): `13, command, packet count, index, 0x10 | useful length, 14 data bytes zero padded, sum of the first 19 bytes & FF`. Live data: per colour `G, R, B, count, LED numbers…`, unlit keys left out, 200 bytes at most, cut into 14-byte pieces. All dark: one packet, fifth byte `23`, three zero bytes. Requests: `07` with fifth byte `00`, `05` with fifth byte `06`. A valid answer has ID `13`, the same command, bit 7 of byte 2 clear; its data starts at byte 5 with `byte 4 & 15` bytes. Expected identity: `06 00 00 00 00 79`. Working reference: `.superpowers/test_sans_fil.py`, proven on the real keyboard; do not run it with `--real`.

A colour whose largest component is under 12 counts as unlit. At most `max_colors` groups: unchanged when they already fit, otherwise the nearest colours are merged into their average, deterministically.

- [ ] **Step 1: Failing tests:** `test_three_white_keys_packet` with the literal 20 bytes `13 88 01 00 17 FF FF FF 03 00 23 70 00…` and its checksum; `test_all_dark_packet`; `test_full_keyboard_six_colours_is_nine_packets`; `test_limits` (99 keys of 99 colours with 25 → ≤ 200 bytes, 0 to 126 LEDs, bad LED or colour → `ValueError`); `test_reduction_keeps_what_fits_and_never_lights_a_dark_key`; `test_guard` (every other command, wrong ID, length, checksum refused); transport with a fake handle: identity good, wrong, silent, unplugged during the questions, lock and handle freed in each failure; discovery: cable preferred, receiver alone, receiver without the collection.
- [ ] **Step 2: Run**, expect failures.
- [ ] **Step 3: Implement.** `reduce_colors` for 99 colours to 6 stays under 5 ms, measured.
- [ ] **Step 4: Full checks green.**
- [ ] **Step 5: Commit** `feat: speak to the 2.4 GHz receiver`.

### Task 8: Wireless lighting

**Files:** Create `rk_gifboard/lighting/output.py`. Modify `lighting/engine.py`, `windows.py`, `ui/lighting_controller.py`, `ui/lighting_panel.py`, `ui/main_window.py`, `ui/app.py`, `messages.py`. Test `tests/lighting/test_output.py`, `test_engine.py`, `tests/ui/…`.

**Interfaces — Produces:**
- `LightOutput` protocol: `wireless: bool`, `show(colors: Mapping[int, Color], still: bool) -> None`, `close() -> None`; `WiredOutput(transport)` (one packet, unchanged bytes) and `WirelessOutput(transport, clock, sleep)` (12 ms after each packet, 25 colours if `still` else 6, an identical image is sent again only after 0.5 s). `open_output(device: DeviceInfo) -> LightOutput`.
- The engine takes an `output_factory` instead of a transport factory, keeps its pacing, and gets `idle_s: Callable[[], float]` and `set_cable(present: bool)`.
- `windows.idle_seconds() -> float` from `GetLastInputInfo`, correct across the 32-bit tick wrap.

**Behaviour:**
- States: `("on", "wireless")` through the receiver; `("waiting", "asleep")`, `("waiting", "not_s98")`; `("waiting", "idle")` after 300 s without input, wireless only, resuming within 1 s of an action.
- `set_cable(True)` while the receiver is in use closes it and reopens on the cable. Unplugging the cable falls back to the receiver at the next retry.
- `stop`, `release` and `close` keep their present guarantees; the constructor's questions (3 s at most) must not make them wait longer than their timeouts, nor block the interface.
- Texts: `wireless` « Par le récepteur sans fil : animation simplifiée pour ménager la batterie. » ; `asleep` « Le clavier ne répond pas en sans fil : éteint, en veille ou hors de portée. » ; `not_s98` « Le clavier relié au récepteur n'est pas un S98. » ; `idle` « En pause sans fil : reprise dès que vous touchez au PC. » The device label shows « S98 en sans fil » when only the receiver is present, and the screen upload still asks for the cable.
- The listener of Task 6 also runs in `("on", "wireless")`.
- A press must not be hidden by the 0.5 s rule: a changed image is always sent.

- [ ] **Step 1: Failing tests** for each line of Behaviour, with fake outputs and clocks, plus `test_wired_bytes_are_unchanged` (same report as `lighting_packet`), `test_upload_takes_the_keyboard_from_the_wireless_light`, `test_idle_never_stops_the_cable`.
- [ ] **Step 2: Run**, expect failures.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Full checks green**, engine tests 10 times in a row.
- [ ] **Step 5: Commit** `feat: light the keyboard without the cable`.

### Task 9: Battery (gated)

Starts only once the user has run `.superpowers/test_batterie.py --real` and the keyboard answered. Its brief is written from that result; spec section 5 is the behaviour. If the keyboard does not answer, this task is dropped and the design says so.

### Task 10: Documentation and 1.2.0

**Files:** Modify `README.md`, `docs/conception-eclairage.md` (wireless section: point to the 1.2 design; out-of-scope list), `docs/conception-eclairage-2.md` (decisions taken while building, measured load), `pyproject.toml` (1.2.0) and any other place holding the version.

- [ ] **Step 1:** README in plain French: picker, « Mes touches », « Réactif » with its privacy rules, wireless with its limits (fewer images when everything is lit, 5-minute pause, no Bluetooth, GIFs need the cable).
- [ ] **Step 2:** Reinstall the package metadata, run the full checks.
- [ ] **Step 3:** Build with `packaging\build.ps1`, start it with `--simulation` and a temporary `LOCALAPPDATA`, check that it stays alive and `journal.txt` is empty, then stop only that process.
- [ ] **Step 4: Commit** `docs: describe the 1.2 lighting`.
