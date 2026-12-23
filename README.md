# RK-Keyboard-OS 🚀
### Custom Host-Side Daemon & Screen Manager for Royal Kludge RK-S98

A lightweight, zero-hardware-risk software driver and interactive screen manager for the **Royal Kludge RK-S98** keyboard (and compatible Sino Wealth / BY3632 models).

Completely replaces the proprietary vendor software (DeviceDriver.exe) with a clean, scriptable Python daemon that gives you full control over the **320×172 color TFT display** and **rotary knob**.

---

## 🌟 Key Features

1. **Interactive Multi-Screen Carousel**:
   - Turn the physical rotary wheel on your keyboard to smoothly cycle between full-screen dashboards on the 320×172 display.
   - Press/click the knob to trigger context-sensitive actions (e.g. Play/Pause media on Screen 2).
2. **Screen 1 — System Monitor**:
   - Real-time CPU arc gauge, core threads, clock frequency, and historical sparkline graph.
   - RAM usage percentage and GB progress bar.
   - Disk space and battery percentage indicators.
3. **Screen 2 — Now Playing (Spotify / YouTube)**:
   - Direct integration with Windows Media API (GlobalSystemMediaTransportControls).
   - Displays live track title, artist name, and a 10-band animated graphic equalizer bouncing to the rhythm.
4. **Screen 3 — Desk Clock & Telemetry**:
   - High-precision digital typography clock (HH:MM:SS), calendar date, system uptime counter, and 2.4G wireless link quality.

---

## 📦 Installation

Ensure you have Python 3.10+ installed on Windows, then install dependencies:

``ash
pip install -r requirements.txt
`

---

## ⚡ Quick Start

``ash
# 1. Start the live Daemon OS (interactive with your keyboard wheel)
python run.py run

# 2. Check keyboard connection and endpoints
python run.py status

# 3. Synchronize physical keyboard clock & battery
python run.py sync-clock

# 4. Generate snapshot previews of all 3 screens
python run.py preview
`

---

## 📂 Project Structure

\\\
RK-Keyboard-OS/
├── run.py                          # Convenient root runner script
├── requirements.txt                # Python dependencies
├── README.md                       # Documentation
└── rk_s98_daemon/
    ├── main.py                     # CLI & daemon event loop
    ├── protocol/
    │   ├── hid_transport.py        # Native Win32 SetupAPI / HID endpoint manager
    │   ├── framing.py              # 2-byte interleaved checksum & chunk framing
    │   └── screen_protocol.py      # Clock synchronization & frame streamer
    ├── screen/
    │   ├── canvas.py               # 320x172 RGB565 offscreen graphics compositor
    │   ├── carousel.py             # Multi-screen carousel state machine
    │   └── widgets/
    │       ├── system_monitor.py   # Screen 1: CPU, RAM, Battery telemetry
    │       ├── now_playing.py      # Screen 2: Spotify / Media + Animated EQ
    │       └── clock_status.py     # Screen 3: Digital clock & system uptime
    └── input/
        └── knob_listener.py        # Real-time rotary knob rotation listener
\\\

---

## 🛡️ Zero Hardware Risk

This software operates strictly over standard **USB HID Feature Reports** (the exact same protocol used by DeviceDriver.exe). It **never modifies or re-flashes the microcontroller's ROM or bootloader**, meaning there is zero chance of bricking your physical keyboard.
