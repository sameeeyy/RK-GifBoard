# RK GifBoard

[![CI](https://github.com/sameeeyy/RK-GifBoard/actions/workflows/ci.yml/badge.svg)](https://github.com/sameeeyy/RK-GifBoard/actions/workflows/ci.yml)

Create images and animations for the screen of the **Royal Kludge RK S98** keyboard, and animate the lights under its keys (French version).

RK GifBoard replaces the screen part of the RK software and adds its own light animations. Keys, macros and the lighting settings saved in the keyboard stay in the RK software.

This is an independent project, not affiliated with Royal Kludge. The application's interface is in French.

![Aurora, fire and reactive effects on the drawn keyboard](docs/images/effects.webp)

| Editor | Lighting |
|---|---|
| ![Editor page: preview of the keyboard's screen, film strip and framing settings](docs/images/editor.png) | ![Lighting page: aurora effect on the drawn keyboard, colours and settings](docs/images/lighting.png) |
| **Themes** | **Reactive effect** |
| ![Themes page: Aurora, Waves, Neon and Particles](docs/images/themes.png) | ![Lighting page: waves spreading from the keys that were struck](docs/images/reactive.png) |

These pictures come from the application with a simulated keyboard.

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

## Send an animation to the screen

1. Connect the keyboard with its USB cable and close the RK software.
2. Open an image, a GIF or a video, or choose a theme.
3. Adjust the framing, the start and end, the text and the colours.
4. Click "Envoyer au clavier" (Send to keyboard) and leave the cable connected until the end.

The last animation you sent opens by itself the next time you start the program, with its settings. « Dernier envoi » (Last sent) brings it back at any time. An online GIF is downloaded again, and only when you click.

Nothing is sent to the screen unless you click.

## Animate the key lights

1. Close the RK software. Connect the USB cable, or only the keyboard's 2.4 GHz receiver (see "Without the cable").
2. Open the **Éclairage** (Lighting) page. The drawing of the keyboard shows the result, even without a keyboard or with the light off.
3. Choose an effect, « Mes touches » (My keys) or « Réactif » (Reactive), and adjust it.
4. Turn on **Allumer** (Turn on). If the light cannot start, the reason is written next to the switch, and the animation starts by itself once the problem is solved.

| Effect | What you see |
|---|---|
| Aurore (Aurora) | wide, waving curtains of light |
| Vagues (Waves) | bright crests separated by dark troughs |
| Pluie (Rain) | separate drops with a fading trail |
| Feu (Fire) | flames rising from the bottom row |
| Plasma | blobs of colour that change shape and mix |
| Respiration (Breathing) | the whole keyboard slowly fading in and out |

**Settings:** one to four colours, speed, brightness, and direction for Aurora, Waves and Rain. Each effect remembers its own colours and direction. « Couleurs d'origine » (Original colours) brings back the colours it started with.

**Choosing a colour:** click a colour square, then use the shade square and the hue bar, or type a code such as `#FFB454`. The change shows at once. « + » adds a colour and « − » removes the chosen one. A click on a **palette** replaces all the colours of the effect. The last ten colours you chose stay at hand.

### My keys

« Mes touches » gives each key a fixed colour.

- Click or drag on the drawn keyboard to apply the chosen colour.
- **Zones** colour a group in one click: all keys, letters, ZQSD, digits, the F row, arrows or the number pad.
- « Gomme » (Eraser) turns keys off. Choosing a colour switches the eraser off.
- « Annuler » (Undo, or Ctrl+Z) takes back a whole gesture, up to 50.

Your painting is kept when you close the program.

### Reactive

With « Réactif », a wave starts from each key you strike. Choose its colours (one per strike, in turn), speed, size and the **background**: black, « Mes touches » or one of the six effects. Where waves meet, their colours mix. The waves and the background each have their own brightness. To try it without turning anything on, click a drawn key.

**Your typing stays private:**

- Keys are taken only from the S98 on its cable (USB ID 258A:0241) or from the 2.4 GHz receiver (258A:0150), and only while the reactive effect is really lighting the keyboard.
- Only the position of the key is kept, long enough to draw its wave.
- Nothing is written to disk or to the log, or sent over the network.
- RK GifBoard cannot slow down or block what you type.

### Presets

« Enregistrer » (Save) keeps the effect and all its settings under a name, including a painting or a reactive background. If the name already belongs to another preset, the application asks before replacing it. « Supprimer » (Delete) removes the chosen preset, without asking. A preset with a painting or a background replaces yours: in « Mes touches », « Annuler » brings the old painting back.

Tick « Rallumer à l'ouverture de l'application » (Turn on again when the application opens) to start the light as soon as you open the program. It is not ticked at first.

### Start with Windows

Tick « Lancer avec Windows » (Start with Windows), at the bottom of the **Éclairage** page. It is not ticked at first.

- When you sign in to Windows, RK GifBoard opens near the clock, without a window. Click its icon to open it. If the icon cannot be shown, the window opens after 30 seconds at most.
- To get your lights back too, also tick « Rallumer à l'ouverture de l'application ». Otherwise they stay off until you turn them on.
- Nothing is ever sent to the keyboard's screen at startup.
- It applies only to your Windows account and needs no administrator rights. Untick the box to remove it. You can also turn it off in Windows, under Settings > Apps > Startup: the box follows.
- If you move the `RK GifBoard` folder or install a new version in another folder, tick the box again.
- The box works only in `RK GifBoard.exe`, not from source or in simulation.

### Without the cable

Without a USB cable, the light goes through the keyboard's **2.4 GHz receiver** by itself, and returns to the cable as soon as you plug it in. The page says so. Bluetooth is not supported.

Wireless has limits:

- When the whole keyboard is lit, the animation is less smooth: about 16 images per second, against 25 with the cable.
- A moving image has 6 colours at most, a « Mes touches » painting up to 25.
- After 5 minutes without touching the PC, the light pauses to save the battery. It comes back at your first action.
- Sending a GIF and setting the clock still need the cable.
- The keyboard's battery level cannot be read from the PC: look at the keyboard's screen.

### Keep the application running

RK GifBoard draws the animation itself, so **it must stay open**.

- If you close the window while the light is on, the program keeps running and its icon stays near the clock, sometimes behind the small arrow. With the light off, closing the window quits.
- **To reopen it:** click the icon, or start RK GifBoard again.
- **To turn the light off or quit:** right-click the icon. "Quitter" means Quit.

The animation pauses while something is sent to the screen or while the clock is set, then continues by itself. It also waits while the RK software is open, the keyboard cannot be reached (unplugged, switched off or asleep) or the computer sleeps.

Nothing is saved in the keyboard: a few seconds after you turn the light off or quit, the keyboard's usual lighting comes back.

## Pages

- **Éditeur** (Editor): the preview shows the colours and speed to expect on the keyboard. Drag the orange handles on the film strip to choose the start and end.
- **Thèmes** (Themes): four animations with colours and text you can choose.
- **GIF en ligne** (Online GIFs): search GIPHY or KLIPY. You need a free key: create it on their website, then paste it into the settings. It is stored in Windows Credential Manager.
- **Bibliothèque** (Library): your saved animations, ready to reopen. Online GIFs are saved as links, because the services do not allow keeping a copy.
- **Éclairage** (Lighting): animates the key lights, as described above.

## Keyboard limits

### Screen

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

### Key lights

- USB cable or 2.4 GHz receiver, and only while RK GifBoard is running and the RK software is closed.
- With the cable, only the keyboard version tried so far (7017) is animated. Without it, the program only checks that the keyboard is an S98.
- The lights do not react to music.
- After you turn on the PC, the lights start only once you have signed in, if you ticked both boxes (see "Start with Windows").

## Where is my data?

In `%LOCALAPPDATA%\RK GifBoard`: library, last animation sent, settings, lighting settings and presets, send counter and error log. The search key is never written there.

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
- `python -m rk_gifboard` opens the window; `--simulation` uses a fake keyboard and sends nothing. Add `--background` to start near the clock, without a window.
- `python -m rk_gifboard status` shows the keyboard's status without sending anything.
- `python -m rk_gifboard send-test` simulates sending a test image; `--real` actually sends it, after confirmation.
- The tests never use the real keyboard.

## Project layout

| Folder | Contents |
|---|---|
| `rk_gifboard/protocol` | packets, USB and wireless connection, sending to the keyboard |
| `rk_gifboard/lighting` | key layout, light effects, animation engine and presets |
| `rk_gifboard/media` | opening and converting images and videos |
| `rk_gifboard/themes` | built-in animations |
| `rk_gifboard/providers` | GIPHY and KLIPY search |
| `rk_gifboard/library` | animations saved on disk |
| `rk_gifboard/ui` | window, pages and the icon near the clock |
| `tests` | tests, organised like the code |
| `packaging` | icon and Windows program build |
| `docs` | README pictures, [design and protocol](docs/conception.md) (in French), [implementation plan](docs/plan-de-realisation.md), [lighting design](docs/conception-eclairage.md), [lighting plan](docs/plan-eclairage.md), [1.2 design](docs/conception-eclairage-2.md) and [1.2 plan](docs/plan-eclairage-2.md) |

## License

The source code is under the [MIT License](LICENSE).

The packaged Windows program also contains third-party software, including x264 and x265, and is distributed as a whole under the GNU GPL version 3. Details are in its `licenses` folder.
