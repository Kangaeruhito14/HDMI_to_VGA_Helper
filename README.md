<div align="center">

<img src="docs/images/icon.png" alt="HDMI to VGA Helper logo: HDMI port converting to VGA port" width="128">

# HDMI to VGA Helper

### One-click fix for HDMI-to-VGA adapters: connect a laptop to a VGA monitor or projector on Windows, Linux and macOS

**No signal? Wrong resolution? Blurry text? Laptop screen won't switch?**
Plug in your HDMI-to-VGA adapter, press one button, and the app troubleshoots the connection and turns the monitor on.

[![Download for Windows](https://img.shields.io/badge/Download-Windows-1f6feb?style=for-the-badge&logo=windows)](https://github.com/Kangaeruhito14/HDMI_to_VGA_Helper/releases/latest/download/HDMI-to-VGA-Helper-Windows.exe)
[![Download for macOS](https://img.shields.io/badge/Download-macOS-1f6feb?style=for-the-badge&logo=apple)](https://github.com/Kangaeruhito14/HDMI_to_VGA_Helper/releases/latest)
[![Download for Linux](https://img.shields.io/badge/Download-Linux-1f6feb?style=for-the-badge&logo=linux&logoColor=white)](https://github.com/Kangaeruhito14/HDMI_to_VGA_Helper/releases/latest/download/HDMI-to-VGA-Helper-Linux-x86_64.tar.gz)

[![Latest release](https://img.shields.io/github/v/release/Kangaeruhito14/HDMI_to_VGA_Helper?label=latest)](https://github.com/Kangaeruhito14/HDMI_to_VGA_Helper/releases/latest)
[![Build](https://github.com/Kangaeruhito14/HDMI_to_VGA_Helper/actions/workflows/release.yml/badge.svg)](https://github.com/Kangaeruhito14/HDMI_to_VGA_Helper/actions/workflows/release.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Free · Open source · No administrator password · No internet · No data collected**

🌐 **Website:** [hdmi-to-vga.github.io](https://hdmi-to-vga.github.io/)

</div>

<table align="center">
  <tr>
    <th>Main window</th>
    <th>Built-in “How to connect” guide</th>
  </tr>
  <tr>
    <td><img src="docs/images/screenshot-main.png" alt="HDMI to VGA Helper main window: choose Monitor only, Mirror or Extend, then Check and Turn On" width="400"></td>
    <td><img src="docs/images/screenshot-howto.png" alt="How to connect an HDMI to VGA adapter between a laptop and a VGA monitor" width="395"></td>
  </tr>
</table>

---

## Will it work on my computer?

Check this **before downloading** so you get the right file.

| Your system | Works? | What you get | Download |
|---|:-:|---|---|
| **Windows 11** (64-bit) | ✅ **Yes** | Everything: Monitor only, Mirror, Extend, safe Turn Off | `HDMI-to-VGA-Helper-Windows.exe` |
| **Windows 10** (64-bit) | ✅ **Yes** | Everything | `HDMI-to-VGA-Helper-Windows.exe` |
| **Windows 11 on ARM** (Surface Pro X, Snapdragon laptops) | ⚠️ Should work | Runs through Windows' built-in x64 emulation — not tested | `HDMI-to-VGA-Helper-Windows.exe` |
| **macOS on Apple Silicon** (M1, M2, M3, M4 …) | ✅ **Yes** | Mirror, Extend, safe Turn Off — **no "Monitor only"** (Apple doesn't allow it) | `…-macOS-AppleSilicon.zip` |
| **macOS on Intel** | ✅ **Yes** | Same as above | `…-macOS-Intel.zip` |
| **Ubuntu 22.04+, Linux Mint 21+, Debian 12+, Fedora 36+, Pop!_OS, Zorin …** on **Xorg / X11** | ✅ **Yes** | Everything, **plus** resolution choice even when the adapter hides the monitor's info | `…-Linux-x86_64.tar.gz` |
| **Same Linux distros on Wayland** (default on new Ubuntu/Fedora) | ⚠️ **Partly** | Detects the adapter and troubleshoots, but you switch modes yourself with **Super + P** — or log in with *Ubuntu on Xorg* for everything | `…-Linux-x86_64.tar.gz` |
| **Linux on ARM** (Raspberry Pi, ARM laptops) | ⚠️ Python only | Use `vga_helper.py` with `python3` and `python3-tk` installed | `vga_helper.py` |
| **Older Linux** (Ubuntu 20.04 or earlier) | ⚠️ Python only | The ready-made download may not start; `vga_helper.py` works with Python 3.8+ | `vga_helper.py` |
| **Windows 7 / 8 / 8.1** | ❌ **No** | Not supported | — |
| **Windows 32-bit** | ❌ **No** | Not supported | — |
| **ChromeOS / Chromebook** | ❌ **No** | ChromeOS doesn't let apps control displays — use ChromeOS *Settings → Device → Displays* | — |
| **Android phones / tablets** | ❌ **No** | Not a desktop system | — |
| **iPhone / iPad (iOS, iPadOS)** | ❌ **No** | Not a desktop system | — |

> **Not sure which you have?**
> **Windows:** Start → Settings → System → About ("System type").
> **Mac:** Apple menu → About This Mac ("Chip": Apple M… = Apple Silicon, "Processor": Intel = Intel).
> **Linux:** on the login screen, the gear icon shows *Xorg* or *Wayland*; or run `echo $XDG_SESSION_TYPE`.

The app checks this itself too: if something isn't possible on your system, it says so clearly instead of failing.

---

## What it does

| | |
|---|---|
| ▶ **Check & Turn On** | Checks the adapter, the cable and the monitor, explains anything that is wrong in plain words, then switches the picture to the monitor. |
| 🖥 **Choose a mode** | **Monitor only** (laptop screen off), **Mirror / Duplicate** (same picture on both), or **Extend** (two separate screens). |
| 🔧 **Fixes "no signal" and wrong resolution** | Cheap HDMI-to-VGA converters often hide the monitor's information (EDID), so the computer guesses a resolution the monitor can't show. The app falls back to a safe resolution that every VGA monitor accepts, and lets you pick a sharper one (1366×768, 1600×900, 1920×1080 …). |
| ⏏ **Turn Off (safe to unplug)** | Brings the laptop screen back before you pull the cable, so you never end up with two black screens. |
| 🛟 **Can't see anything? It undoes itself** | After every change it asks *"Can you see this?"*. No answer in 15 seconds → it switches back automatically. |
| 📖 **How to connect** | Built-in picture guide showing which end goes where. |

<p align="center"><img src="docs/images/hdmi-to-vga-adapter.jpg" alt="HDMI to VGA adapter converter cable: gold HDMI plug for the laptop, blue VGA port for the monitor" width="360"></p>

**You need:** a laptop or PC with an HDMI port, an **HDMI-to-VGA adapter** like the one above, and a VGA monitor or projector with its VGA cable.

---

## Download & install (about one minute)

Pick your system on the **[latest release page](https://github.com/Kangaeruhito14/HDMI_to_VGA_Helper/releases/latest)**:

| System | File | How to start |
|---|---|---|
| **Windows 10 / 11** | `HDMI-to-VGA-Helper-Windows.exe` | Double-click. |
| **macOS (Apple M1/M2/M3/M4)** | `HDMI-to-VGA-Helper-macOS-AppleSilicon.zip` | Unzip, then double-click **HDMI to VGA Helper**. |
| **macOS (Intel)** | `HDMI-to-VGA-Helper-macOS-Intel.zip` | Unzip, then double-click **HDMI to VGA Helper**. |
| **Linux (Ubuntu, Mint, Debian, Fedora …)** | `HDMI-to-VGA-Helper-Linux-x86_64.tar.gz` | Extract, then double-click **HDMI-to-VGA-Helper**. |
| **Any system with Python 3.8+** | `vga_helper.py` | `python3 vga_helper.py` |

On first start the app shows exactly what it will do on your computer. Press **Accept & Continue** — tick **Install** to add it to your Start Menu / applications menu so you can open it like any other program.

### First start: the security warning is normal

The app is free and not paid-signed by Microsoft or Apple, so your system asks once:

- **Windows** – "Windows protected your PC" → click **More info** → **Run anyway**.
- **macOS** – "cannot be opened because the developer cannot be verified" → right-click the app → **Open** → **Open**. On macOS 15+: **System Settings → Privacy & Security → Open Anyway**.
- **Linux** – if double-clicking does nothing: right-click the file → **Properties** → enable **Allow executing file as program** (or run `chmod +x HDMI-to-VGA-Helper`).

The full source code is the single file [`vga_helper.py`](vga_helper.py) in this repository — the downloads are built from it automatically by [GitHub Actions](.github/workflows/release.yml), so you can check exactly what you run.

---

## How to use

1. Plug the adapter's HDMI end into the laptop and the VGA cable into the monitor. Switch the monitor on and set its input to **VGA / Analog**.
2. Open **HDMI to VGA Helper**, choose **Monitor only**, **Mirror** or **Extend**.
3. Press **▶ Check & Turn On**. Read the troubleshooting report, then click **Yes, keep it** when the picture looks right.
4. Text too big or blurry? Choose a higher **Resolution** (try 1366×768 first) and press the button again.
5. Before unplugging, press **⏏ Turn Off (safe to unplug)**.

### From the terminal

```bash
python3 vga_helper.py on --mode monitor        # troubleshoot and turn on (monitor only)
python3 vga_helper.py on --mode extend --res 1366x768
python3 vga_helper.py off                      # before unplugging
python3 vga_helper.py check                    # troubleshooting report only
python3 vga_helper.py status                   # what is on right now
python3 vga_helper.py --selftest               # built-in tests, changes nothing
```

After installing on Linux, the same commands work as `hdmi-to-vga-helper on`, `hdmi-to-vga-helper off`, …

---

## Troubleshooting: HDMI to VGA adapter not working

### Why does my monitor say "No Signal" with an HDMI to VGA adapter?
Most often the monitor is on the wrong input (set it to **VGA / Analog / D-Sub**), the VGA cable is loose (tighten both screws), or the laptop has not switched the picture to the adapter yet. Press **Check & Turn On** — the report tells you which one it is.

### The monitor shows "Out of Range" or "Input not supported"
The computer picked a resolution or refresh rate the monitor can't display, because the adapter didn't pass the monitor's information (EDID). Choose **auto** — it uses 1024×768 @ 60 Hz, which every VGA monitor accepts — then try a sharper resolution.

### Text looks blurry or too big on the VGA monitor
You are running below the monitor's native resolution. Pick a higher one from the **Resolution** list. Most 18.5–20" VGA monitors are 1366×768 or 1600×900; 21–24" are often 1920×1080. Many monitors also have an **Auto Adjust** button that sharpens and centres a VGA picture.

### The picture flickers, has lines, or goes black randomly
Re-seat the adapter, avoid long or thin VGA cables, and if your adapter has a small micro-USB power cable, plug it into a USB port — some laptops' HDMI ports can't power the converter alone.

### My laptop doesn't detect the HDMI to VGA adapter at all
Push the adapter fully into the HDMI port, try another HDMI port if you have one, and restart once with the adapter plugged in. If the report still says *Nothing is plugged in*, the adapter itself may be faulty — try it on another computer.

### Can I use the monitor alone with the laptop lid open?
Yes on Windows and Linux: choose **Monitor only** — the laptop screen turns off and the keyboard and touchpad keep working. macOS doesn't allow apps to do this; use **Mirror**, or close the lid with the charger and an external keyboard/mouse connected (clamshell mode).

### I'm on Ubuntu with Wayland
Wayland doesn't let apps change the screen layout. The app still detects the adapter and tells you what's wrong; switch modes with **Super + P**, or choose **Ubuntu on Xorg** at the login screen (gear icon) for full one-click control.

---

## What runs on your computer

| System | Uses | Admin password? |
|---|---|---|
| Windows | The Windows display API (`SetDisplayConfig`) — the same switch as **Win + P** | No |
| Linux | `xrandr`, the standard X11 screen tool | No |
| macOS | Apple's CoreGraphics display API — the same as **System Settings → Displays** | No |

Settings are stored in a small file (`~/.config/hdmi-to-vga-helper/` on Linux, `%APPDATA%\hdmi-to-vga-helper\` on Windows, `~/Library/Application Support/hdmi-to-vga-helper/` on macOS). Nothing is sent anywhere. **Uninstall** is a button in the app.

## Feature support

| | Windows | Linux (X11) | Linux (Wayland) | macOS |
|---|:-:|:-:|:-:|:-:|
| Detect adapter & troubleshoot | ✅ | ✅ | ✅ | ✅ |
| Monitor only | ✅ | ✅ | Super + P | ❌ (Apple limitation) |
| Mirror / Duplicate | ✅ | ✅ | Super + P | ✅ |
| Extend | ✅ | ✅ | Super + P | ✅ |
| Choose resolution, even without EDID | via Display Settings | ✅ | via Settings | via System Settings |
| Auto switch-back safety | ✅ | ✅ | — | ✅ |

## Build from source

```bash
pip install pyinstaller pillow
pyinstaller --onefile --windowed --name HDMI-to-VGA-Helper --icon docs/images/icon.png vga_helper.py
```

Releases are built and tested automatically on Windows, macOS and Linux when a version tag (`v1.0.0`) is pushed.

---

<sub>Keywords: HDMI to VGA adapter, HDMI to VGA converter not working, HDMI to VGA no signal, laptop to VGA monitor, connect laptop to projector, external monitor not detected, second monitor setup, duplicate screen, extend display, mirror display, monitor only mode, VGA resolution fix, out of range VGA, EDID missing, xrandr, Windows 11, Windows 10, Ubuntu, Linux Mint, macOS.</sub>

**License:** [MIT](LICENSE) — free for everyone. Issues and ideas are welcome in [Issues](https://github.com/Kangaeruhito14/HDMI_to_VGA_Helper/issues).
