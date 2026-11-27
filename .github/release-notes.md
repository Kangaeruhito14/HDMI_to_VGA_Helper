## Download the file for your system

| Your system | Download | Works? |
|---|---|---|
| **Windows 10 / 11 (64-bit)** | `HDMI-to-VGA-Helper-Windows.exe` | ✅ Everything |
| **Mac with Apple M1/M2/M3/M4** | `HDMI-to-VGA-Helper-macOS-AppleSilicon.zip` | ✅ Mirror & Extend (no "Monitor only" — Apple limitation) |
| **Mac with Intel processor** | `HDMI-to-VGA-Helper-macOS-Intel.zip` | ✅ Mirror & Extend |
| **Linux x86_64** (Ubuntu 22.04+, Mint 21+, Debian 12+, Fedora 36+) | `HDMI-to-VGA-Helper-Linux-x86_64.tar.gz` | ✅ Everything on Xorg · ⚠️ Partly on Wayland |
| **Any system with Python 3.8+** (incl. Raspberry Pi / ARM Linux) | `vga_helper.py` | Run `python3 vga_helper.py` |
| Windows 7/8, 32-bit Windows, Chromebook, Android, iPhone/iPad | — | ❌ Not supported |

## Start it

1. **Windows:** double-click the `.exe`. If you see *"Windows protected your PC"* → **More info** → **Run anyway**.
2. **macOS:** unzip, double-click **HDMI to VGA Helper**. If macOS blocks it → right-click → **Open** → **Open** (macOS 15+: System Settings → Privacy & Security → **Open Anyway**).
3. **Linux:** extract, double-click **HDMI-to-VGA-Helper**. If nothing happens → right-click → Properties → **Allow executing file as program**.

Press **Accept & Continue** (tick **Install** to add it to your Start Menu / apps menu), choose **Monitor only**, **Mirror** or **Extend**, and press **▶ Check & Turn On**. Before unplugging, press **⏏ Turn Off**.

These downloads are built automatically from [`vga_helper.py`](https://github.com/Kangaeruhito14/HDMI_to_VGA_Helper/blob/main/vga_helper.py) and tested on Windows, macOS and Linux by GitHub Actions.
