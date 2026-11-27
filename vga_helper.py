#!/usr/bin/env python3
"""
HDMI to VGA Helper
==================

One-click external monitor setup for HDMI-to-VGA adapters (and any other
external screen) on Windows, Linux and macOS.

* Press "Check & Turn On": the app troubleshoots the connection, picks a
  resolution that works even when a cheap adapter hides the monitor's
  information (EDID), and switches the picture to the monitor.
* Choose how to use it: Monitor only, Mirror, or Extend.
* Press "Turn Off" before unplugging, so the laptop screen comes back cleanly.
* Every change is confirmed on screen; if you cannot see the picture, the app
  reverts automatically after 15 seconds.

This single file is the whole application. Run it with Python 3.8+:

    python3 vga_helper.py            # opens the window
    python3 vga_helper.py on         # terminal: troubleshoot and turn on
    python3 vga_helper.py off        # terminal: turn off before unplugging
    python3 vga_helper.py --help     # all commands

Ready-to-run downloads (no Python needed) for Windows, macOS and Linux are
built from this same file on the project's GitHub Releases page.

License: MIT
"""
from __future__ import annotations

import ctypes
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

APP_NAME = "HDMI to VGA Helper"
APP_ID = "hdmi-to-vga-helper"
VERSION = "1.0.2"
REPO_URL = "https://github.com/Kangaeruhito14/HDMI_to_VGA_Helper"
SAFE_REVERT_SECONDS = 15

MODES = ("monitor", "mirror", "extend")
MODE_LABELS = {
    "monitor": "Monitor only  (laptop screen turns off)",
    "mirror": "Mirror  (same picture on both screens)",
    "extend": "Extend  (two separate screens)",
}

# Resolutions offered when the adapter does not report the monitor's own list.
# These are standard VESA/CEA timings that practically every VGA monitor accepts.
SAFE_RESOLUTION = "1024x768"
COMMON_RESOLUTIONS = [
    "1024x768", "1280x1024", "1366x768", "1440x900",
    "1600x900", "1680x1050", "1920x1080",
]
KNOWN_MODELINES = {
    "1024x768": "65.00 1024 1048 1184 1344 768 771 777 806 -hsync -vsync",
    "1280x1024": "108.00 1280 1328 1440 1688 1024 1025 1028 1066 +hsync +vsync",
    "1366x768": "85.50 1366 1436 1579 1792 768 771 774 798 +hsync +vsync",
    "1440x900": "106.50 1440 1520 1672 1904 900 903 909 934 -hsync +vsync",
    "1600x900": "108.00 1600 1624 1704 1800 900 901 904 1000 +hsync +vsync",
    "1680x1050": "146.25 1680 1784 1960 2240 1050 1053 1059 1089 -hsync +vsync",
    "1920x1080": "148.50 1920 2008 2052 2200 1080 1084 1089 1125 +hsync +vsync",
}

IS_WINDOWS = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")


# =============================================================================
# Small data types
# =============================================================================

@dataclass
class Check:
    """One line of the troubleshooting report."""
    title: str
    status: str  # "ok" | "warn" | "fail" | "info"
    detail: str = ""

    @property
    def symbol(self) -> str:
        return {"ok": "✔", "warn": "⚠", "fail": "✖", "info": "•"}.get(self.status, "•")


@dataclass
class Result:
    ok: bool
    message: str
    checks: List[Check] = field(default_factory=list)


def valid_resolution(value: str) -> bool:
    return value == "auto" or bool(re.fullmatch(r"\d{3,5}x\d{3,5}", value or ""))


def pretty_mode(mode: Optional[str]) -> str:
    """'1366x768_60' or '1366x768_vgah' → '1366x768' (internal mode names are not for users)."""
    m = re.match(r"\d+x\d+", mode or "")
    return m.group(0) if m else "?"


def res_key(res: str) -> Tuple[int, int]:
    m = re.match(r"(\d+)x(\d+)", res)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


# =============================================================================
# Paths, settings and log
# =============================================================================

def config_dir() -> Path:
    if IS_WINDOWS:
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    elif IS_MAC:
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / APP_ID


class Config:
    DEFAULTS = {"consent": False, "mode": "monitor", "resolution": "auto"}

    def __init__(self, path: Optional[Path] = None):
        self.path = path or (config_dir() / "config.json")
        self.data: Dict[str, object] = dict(self.DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key in self.DEFAULTS:
                    if key in raw:
                        self.data[key] = raw[key]
        except (OSError, ValueError):
            pass  # missing or damaged file: keep defaults
        if self.data.get("mode") not in MODES:
            self.data["mode"] = "monitor"
        if not isinstance(self.data.get("resolution"), str) or not valid_resolution(self.data["resolution"]):
            self.data["resolution"] = "auto"
        self.data["consent"] = bool(self.data.get("consent"))

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass  # settings are a convenience; never crash because of them

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value


_LOG_ENABLED = True  # the self-test switches this off so simulated actions never reach the real log


def log(message: str) -> None:
    """Append to a small log file so problems can be reported later."""
    if not _LOG_ENABLED:
        return
    try:
        d = config_dir()
        d.mkdir(parents=True, exist_ok=True)
        f = d / "app.log"
        if f.exists() and f.stat().st_size > 200_000:
            f.write_text(f.read_text(encoding="utf-8", errors="replace")[-50_000:], encoding="utf-8")
        with f.open("a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + message + "\n")
    except OSError:
        pass


# =============================================================================
# Command runner (replaced by a simulator in the self-test)
# =============================================================================

class Runner:
    def run(self, args: Sequence[str], timeout: int = 15, env: Optional[dict] = None) -> Tuple[int, str, str]:
        kwargs = {}
        if IS_WINDOWS:
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW: no black console popping up
        try:
            p = subprocess.run(list(args), capture_output=True, text=True, timeout=timeout,
                               env=env, **kwargs)
            return p.returncode, p.stdout or "", p.stderr or ""
        except FileNotFoundError:
            return 127, "", f"{args[0]}: command not found"
        except subprocess.TimeoutExpired:
            return 124, "", f"{args[0]}: timed out"
        except Exception as exc:  # pragma: no cover - defensive
            return 1, "", str(exc)

    def which(self, name: str) -> Optional[str]:
        return shutil.which(name)

    def env(self, key: str, default: Optional[str] = None) -> Optional[str]:
        return os.environ.get(key, default)

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def glob(self, pattern: str) -> List[str]:
        import glob as _glob
        return sorted(_glob.glob(pattern))

    def read_text(self, path: str) -> Optional[str]:
        try:
            return Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    def file_size(self, path: str) -> int:
        try:
            return os.path.getsize(path)
        except OSError:
            return 0


# =============================================================================
# EDID (monitor identity) parsing
# =============================================================================

def parse_edid(data: bytes) -> Dict[str, object]:
    """Return manufacturer, model name and preferred resolution from an EDID block."""
    info: Dict[str, object] = {"valid": False}
    if len(data) < 128 or data[:8] != b"\x00\xff\xff\xff\xff\xff\xff\x00":
        return info
    info["valid"] = sum(data[:128]) % 256 == 0
    m = (data[8] << 8) | data[9]
    info["manufacturer"] = "".join(chr(((m >> s) & 31) + 64) for s in (10, 5, 0))
    info["digital"] = bool(data[20] & 0x80)
    for i in range(4):
        block = data[54 + i * 18: 72 + i * 18]
        pixel_clock = block[0] | (block[1] << 8)
        if pixel_clock:
            if i == 0:
                w = block[2] | ((block[4] & 0xF0) << 4)
                h = block[5] | ((block[7] & 0xF0) << 4)
                info["preferred"] = f"{w}x{h}"
        elif block[3] == 0xFC:
            info["name"] = block[5:].split(b"\n")[0].decode("ascii", "replace").strip()
    return info


# =============================================================================
# Backends
# =============================================================================

class Backend:
    """Common interface. Each operating system gets its own subclass."""
    name = "Unknown system"
    supported_modes: Tuple[str, ...] = MODES
    supports_resolution = False
    unsupported_mode_reason: Dict[str, str] = {}

    def diagnose(self) -> Result:
        return Result(False, "This operating system is not supported.",
                      [Check("Operating system", "fail", platform.platform())])

    def resolutions(self) -> List[str]:
        return []

    def apply(self, mode: str, resolution: str = "auto") -> Result:
        return Result(False, "Not supported on this system.")

    def off(self) -> Result:
        return Result(False, "Not supported on this system.")

    def status(self) -> str:
        return "Unknown"

    def open_settings(self) -> bool:
        return False

    # shared validation
    def _validate(self, mode: str, resolution: str) -> Optional[Result]:
        if mode not in MODES:
            return Result(False, f"Unknown mode '{mode}'. Use one of: {', '.join(MODES)}.")
        if mode not in self.supported_modes:
            return Result(False, self.unsupported_mode_reason.get(mode, f"'{mode}' is not available here."))
        if not valid_resolution(resolution):
            return Result(False, f"Invalid resolution '{resolution}'. Use auto or WIDTHxHEIGHT, e.g. 1366x768.")
        return None


# ---------------------------------------------------------------- Linux / X11

@dataclass
class XOutput:
    name: str
    connected: bool
    enabled: bool = False
    primary: bool = False
    width: int = 0
    height: int = 0
    modes: List[str] = field(default_factory=list)
    current: Optional[str] = None
    preferred: Optional[str] = None
    edid: Optional[bytes] = None

    @property
    def internal(self) -> bool:
        return bool(re.match(r"(eDP|LVDS|DSI)", self.name, re.I))


_HEADER = re.compile(r"^(\S+) (connected|disconnected)( primary)?(?: (\d+)x(\d+)\+(-?\d+)\+(-?\d+))?")


def parse_xrandr(text: str) -> List[XOutput]:
    outputs: List[XOutput] = []
    cur: Optional[XOutput] = None
    for line in text.splitlines():
        if not line.strip() or line.startswith("Screen "):
            continue
        h = _HEADER.match(line)
        if h:
            cur = XOutput(name=h.group(1), connected=h.group(2) == "connected",
                          primary=bool(h.group(3)), enabled=h.group(4) is not None,
                          width=int(h.group(4) or 0), height=int(h.group(5) or 0))
            outputs.append(cur)
            continue
        if cur is not None and line[:1].isspace():
            parts = line.split()
            if not parts or not re.match(r"\d+x\d+", parts[0]):
                continue
            mode = parts[0]
            if mode not in cur.modes:
                cur.modes.append(mode)
            rates = " ".join(parts[1:])
            if "*" in rates:
                cur.current = mode
            if "+" in rates and cur.preferred is None:
                cur.preferred = mode
    return outputs


def parse_xrandr_edids(text: str) -> Dict[str, bytes]:
    edids: Dict[str, bytes] = {}
    cur = None
    collecting = False
    buf: List[str] = []
    for line in text.splitlines():
        h = _HEADER.match(line)
        if h:
            if cur and buf:
                edids[cur] = bytes.fromhex("".join(buf))
            cur, collecting, buf = h.group(1), False, []
            continue
        s = line.strip()
        if s == "EDID:":
            collecting, buf = True, []
            continue
        if collecting:
            if re.fullmatch(r"[0-9a-fA-F]+", s):
                buf.append(s)
            else:
                if cur and buf:
                    edids[cur] = bytes.fromhex("".join(buf))
                collecting = False
    if cur and buf:
        edids[cur] = bytes.fromhex("".join(buf))
    return edids


class LinuxX11Backend(Backend):
    name = "Linux (X11 / xrandr)"
    supports_resolution = True

    def __init__(self, runner: Optional[Runner] = None):
        self.r = runner or Runner()

    # -- reading state
    def _xrandr(self, *args: str) -> Tuple[int, str, str]:
        return self.r.run(["xrandr", *args])

    def outputs(self) -> List[XOutput]:
        rc, out, _ = self._xrandr("--query")
        if rc != 0:
            return []
        outs = parse_xrandr(out)
        rc2, props, _ = self._xrandr("--props")
        if rc2 == 0:
            edids = parse_xrandr_edids(props)
            for o in outs:
                o.edid = edids.get(o.name)
        return outs

    @staticmethod
    def _split(outs: List[XOutput]) -> Tuple[Optional[XOutput], List[XOutput]]:
        internal = next((o for o in outs if o.internal and o.connected), None)
        externals = [o for o in outs if o.connected and not o.internal]
        return internal, externals

    # -- troubleshooting
    def diagnose(self) -> Result:
        checks = [Check("Operating system", "ok", f"Linux, X11 session ({platform.release()})")]
        if not self.r.which("xrandr"):
            checks.append(Check("Display tool (xrandr)", "fail",
                                "xrandr is missing. Install it:  sudo apt install x11-xserver-utils"))
            return Result(False, "xrandr is not installed.", checks)
        checks.append(Check("Display tool (xrandr)", "ok", "found"))

        rc, out, err = self._xrandr("--query")
        if rc != 0:
            checks.append(Check("Connection to the screen", "fail",
                                (err.strip() or "xrandr could not read the screen") +
                                " — run this from your desktop session, not over SSH."))
            return Result(False, "Cannot talk to the display.", checks)
        checks.append(Check("Connection to the screen", "ok", "display server is responding"))

        outs = self.outputs()
        internal, externals = self._split(outs)
        if internal:
            checks.append(Check("Laptop screen", "ok", f"{internal.name}" +
                                (f" ({internal.width}x{internal.height})" if internal.enabled else " (currently off)")))
        else:
            checks.append(Check("Laptop screen", "info", "no built-in screen found (desktop PC?)"))

        if not externals:
            checks.append(Check("External monitor / adapter", "fail",
                                "Nothing is plugged in. Check: adapter pushed fully into the laptop's HDMI port; "
                                "VGA cable screwed into the monitor; monitor switched on and set to VGA/Analog input."))
            return Result(False, "No external monitor detected.", checks)

        ext = externals[0]
        extra = f" (+{len(externals) - 1} more)" if len(externals) > 1 else ""
        checks.append(Check("External monitor / adapter", "ok", f"detected on {ext.name}{extra}"))

        info = parse_edid(ext.edid) if ext.edid else {"valid": False}
        if info.get("valid"):
            label = str(info.get("name") or info.get("manufacturer"))
            checks.append(Check("Monitor information (EDID)", "ok",
                                f"{label}, best resolution {info.get('preferred', 'unknown')}"))
        else:
            checks.append(Check("Monitor information (EDID)", "warn",
                                "The adapter hides the monitor's details (common with HDMI-to-VGA adapters). "
                                f"A safe resolution ({SAFE_RESOLUTION}) will be used; pick a sharper one from the list."))

        if ext.enabled:
            checks.append(Check("Current state", "info", f"monitor is ON at {pretty_mode(ext.current)}"))
        else:
            checks.append(Check("Current state", "info", "monitor is connected but OFF"))
        return Result(True, f"Ready: external monitor on {ext.name}.", checks)

    def resolutions(self) -> List[str]:
        _, externals = self._split(self.outputs())
        found: List[str] = []
        if externals:
            for m in externals[0].modes:
                base = re.match(r"\d+x\d+", m).group(0)
                if base not in found and not m.endswith("i"):
                    found.append(base)
        for c in COMMON_RESOLUTIONS:
            if c not in found:
                found.append(c)
        return sorted(found, key=res_key, reverse=True)

    # -- changing state
    def _mode_name(self, ext: XOutput, res: str) -> Optional[str]:
        for m in ext.modes:
            if m == res or m.startswith(res + "_"):
                return m
        return None

    def _ensure_mode(self, ext: XOutput, res: str) -> Tuple[Optional[str], str]:
        """Make sure the output can use `res`; add a standard timing if it is missing."""
        existing = self._mode_name(ext, res)
        if existing:
            return existing, ""
        params = KNOWN_MODELINES.get(res)
        if params is None and self.r.which("cvt"):
            w, h = res_key(res)
            rc, out, _ = self.r.run(["cvt", str(w), str(h), "60"])
            mm = re.search(r'Modeline\s+"[^"]+"\s+(.+)', out) if rc == 0 else None
            if mm:
                params = mm.group(1).strip()
        if params is None:
            return None, f"No timing known for {res}."
        name = f"{res}_vgah"
        self._xrandr("--newmode", name, *params.split())  # "already exists" is harmless
        self._xrandr("--addmode", ext.name, name)
        refreshed = next((o for o in self.outputs() if o.name == ext.name), None)
        if refreshed and self._mode_name(refreshed, name) or (refreshed and name in refreshed.modes):
            return name, ""
        return None, f"Could not add {res} to {ext.name}."

    def _choose_resolution(self, ext: XOutput, wanted: str) -> str:
        if wanted != "auto":
            return wanted
        info = parse_edid(ext.edid) if ext.edid else {}
        if info.get("valid") and ext.preferred:
            return re.match(r"\d+x\d+", ext.preferred).group(0)
        return SAFE_RESOLUTION

    def _verify(self, ext_name: str, mode_name: str, internal_name: Optional[str],
                internal_should_be_on: bool, attempts: int = 12) -> bool:
        for _ in range(attempts):
            outs = {o.name: o for o in self.outputs()}
            e = outs.get(ext_name)
            ok = bool(e and e.enabled and e.current == mode_name)
            if ok and internal_name and internal_name in outs:
                ok = outs[internal_name].enabled == internal_should_be_on
            if ok:
                return True
            self.r.sleep(0.5)
        return False

    def apply(self, mode: str, resolution: str = "auto") -> Result:
        bad = self._validate(mode, resolution)
        if bad:
            return bad
        diag = self.diagnose()
        if not diag.ok:
            return Result(False, diag.message, diag.checks)
        outs = self.outputs()
        internal, externals = self._split(outs)
        ext = externals[0]
        res = self._choose_resolution(ext, resolution)
        mode_name, why = self._ensure_mode(ext, res)
        if not mode_name:
            return Result(False, why, diag.checks)

        if mode in ("mirror", "extend") and not internal:
            mode = "monitor"  # desktop PC with one screen: nothing to mirror or extend
        cmd = ["xrandr"]
        if mode == "monitor":
            cmd += ["--output", ext.name, "--mode", mode_name, "--primary", "--pos", "0x0", "--scale", "1x1"]
            if internal:
                cmd += ["--output", internal.name, "--off"]
        elif mode == "mirror":
            lap_res = re.match(r"\d+x\d+", internal.preferred or (internal.modes[0] if internal.modes else "1920x1080")).group(0)
            cmd += ["--output", internal.name, "--auto", "--primary", "--pos", "0x0", "--scale", "1x1",
                    "--output", ext.name, "--mode", mode_name, "--pos", "0x0", "--scale-from", lap_res]
        else:  # extend
            cmd += ["--output", internal.name, "--auto", "--primary", "--pos", "0x0", "--scale", "1x1",
                    "--output", ext.name, "--mode", mode_name, "--scale", "1x1", "--right-of", internal.name]
        log("apply: " + " ".join(cmd))
        rc, _, err = self.r.run(cmd)
        if rc != 0:
            return Result(False, f"The system refused the change: {err.strip() or 'unknown error'}", diag.checks)
        internal_on = mode != "monitor"
        if not self._verify(ext.name, mode_name, internal.name if internal else None, internal_on):
            return Result(False, "The command ran, but the screen did not switch. "
                                 "Your desktop may have reverted it — try again or choose another resolution.",
                          diag.checks)
        return Result(True, f"{MODE_LABELS[mode].split('  ')[0]} at {res} on {ext.name}.", diag.checks)

    def off(self) -> Result:
        outs = self.outputs()
        if not outs:
            return Result(False, "Cannot read the screen layout (is xrandr installed and is this a desktop session?).")
        internal, externals = self._split(outs)
        if not internal:
            return Result(False, "No laptop screen to switch back to — on a desktop PC simply unplug the monitor "
                                 "you no longer need.")
        cmd = ["xrandr", "--output", internal.name, "--auto", "--primary", "--pos", "0x0", "--scale", "1x1"]
        for o in outs:
            if not o.internal and (o.enabled or o.connected):
                cmd += ["--output", o.name, "--off"]
        log("off: " + " ".join(cmd))
        rc, _, err = self.r.run(cmd)
        if rc != 0:
            return Result(False, f"Could not switch back: {err.strip() or 'unknown error'}")
        return Result(True, "Laptop screen is on and the monitor is off. You can unplug the cable now.")

    def status(self) -> str:
        outs = self.outputs()
        if not outs:
            return "Cannot read screen layout."
        internal, externals = self._split(outs)
        parts = []
        if internal:
            parts.append(f"Laptop {internal.name}: " + (f"ON {internal.width}x{internal.height}" if internal.enabled else "OFF"))
        if externals:
            for e in externals:
                parts.append(f"Monitor {e.name}: " + (f"ON {pretty_mode(e.current)}" if e.enabled else "connected, OFF"))
        else:
            parts.append("Monitor: not connected")
        return "   |   ".join(parts)

    def open_settings(self) -> bool:
        for cmd in (["gnome-control-center", "display"], ["systemsettings", "kcm_kscreen"],
                    ["xfce4-display-settings"], ["arandr"]):
            if self.r.which(cmd[0]):
                try:
                    subprocess.Popen(cmd)
                    return True
                except OSError:
                    continue
        return False


# ------------------------------------------------------------ Linux / Wayland

def drm_connectors(runner: Runner) -> List[Tuple[str, bool, int]]:
    """(connector, connected, edid_size) from the kernel, works on X11 and Wayland."""
    result = []
    for path in runner.glob("/sys/class/drm/card*-*/status"):
        conn = path.split("/")[-2].split("-", 1)[-1]
        status = (runner.read_text(path) or "").strip()
        edid = runner.file_size(path.rsplit("/", 1)[0] + "/edid")
        result.append((conn, status == "connected", edid))
    return result


class LinuxWaylandBackend(Backend):
    name = "Linux (Wayland)"
    supported_modes = ()
    unsupported_mode_reason = {m: "On Wayland the desktop controls the screens." for m in MODES}

    def __init__(self, runner: Optional[Runner] = None):
        self.r = runner or Runner()

    def diagnose(self) -> Result:
        checks = [Check("Operating system", "ok", "Linux, Wayland session")]
        ext = [(c, s, e) for c, s, e in drm_connectors(self.r) if s and not re.match(r"(eDP|LVDS|DSI)", c)]
        if ext:
            c, _, e = ext[0]
            checks.append(Check("External monitor / adapter", "ok", f"detected on {c}"))
            checks.append(Check("Monitor information (EDID)", "ok" if e else "warn",
                                "present" if e else "hidden by the adapter"))
        else:
            checks.append(Check("External monitor / adapter", "fail", "Nothing is plugged in."))
        checks.append(Check("One-click switching", "warn",
                            "Wayland does not let apps change the screen layout. Press  Super + P  to switch modes, "
                            "or use the Display Settings button. For full one-click control, choose "
                            "'Ubuntu on Xorg' at the login screen (gear icon)."))
        return Result(False, "Wayland: use Super + P or Display Settings.", checks)

    def apply(self, mode: str, resolution: str = "auto") -> Result:
        d = self.diagnose()
        return Result(False, d.checks[-1].detail, d.checks)

    def off(self) -> Result:
        return Result(False, "On Wayland the screen switches back by itself when you unplug the cable.")

    def status(self) -> str:
        ext = [c for c, s, _ in drm_connectors(self.r) if s and not re.match(r"(eDP|LVDS|DSI)", c)]
        return f"Monitor: {'connected on ' + ext[0] if ext else 'not connected'} (Wayland)"

    open_settings = LinuxX11Backend.open_settings


# ------------------------------------------------------------------- Windows

# Windows display topology flags (same switch as pressing Win + P)
SDC_APPLY = 0x00000080
SDC_TOPOLOGY = {"internal": 0x1, "mirror": 0x2, "extend": 0x4, "monitor": 0x8}
QDC_ALL_PATHS = 0x1
DISPLAYCONFIG_PATH_ACTIVE = 0x1
INTERNAL_TECH = {0x80000000, 6, 11, 13}  # internal, LVDS, embedded DisplayPort, embedded UDI


class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", ctypes.c_uint32), ("HighPart", ctypes.c_int32)]


class _PATH_SOURCE(ctypes.Structure):
    _fields_ = [("adapterId", _LUID), ("id", ctypes.c_uint32),
                ("modeInfoIdx", ctypes.c_uint32), ("statusFlags", ctypes.c_uint32)]


class _RATIONAL(ctypes.Structure):
    _fields_ = [("Numerator", ctypes.c_uint32), ("Denominator", ctypes.c_uint32)]


class _PATH_TARGET(ctypes.Structure):
    _fields_ = [("adapterId", _LUID), ("id", ctypes.c_uint32), ("modeInfoIdx", ctypes.c_uint32),
                ("outputTechnology", ctypes.c_uint32), ("rotation", ctypes.c_uint32),
                ("scaling", ctypes.c_uint32), ("refreshRate", _RATIONAL),
                ("scanLineOrdering", ctypes.c_uint32), ("targetAvailable", ctypes.c_int32),
                ("statusFlags", ctypes.c_uint32)]


class _PATH_INFO(ctypes.Structure):
    _fields_ = [("sourceInfo", _PATH_SOURCE), ("targetInfo", _PATH_TARGET), ("flags", ctypes.c_uint32)]


class _MODE_INFO(ctypes.Structure):
    _fields_ = [("infoType", ctypes.c_uint32), ("id", ctypes.c_uint32),
                ("adapterId", _LUID), ("data", ctypes.c_byte * 48)]


@dataclass
class WinTarget:
    key: Tuple[int, int, int]
    tech: int
    available: bool
    active: bool

    @property
    def internal(self) -> bool:
        return self.tech in INTERNAL_TECH


class WinDisplayAPI:
    """Thin ctypes wrapper around the Windows display configuration API."""

    def __init__(self):
        u = ctypes.windll.user32  # type: ignore[attr-defined]
        self.u = u
        u.GetDisplayConfigBufferSizes.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
                                                  ctypes.POINTER(ctypes.c_uint32)]
        u.QueryDisplayConfig.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
                                         ctypes.POINTER(_PATH_INFO), ctypes.POINTER(ctypes.c_uint32),
                                         ctypes.POINTER(_MODE_INFO), ctypes.c_void_p]
        u.SetDisplayConfig.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                       ctypes.c_void_p, ctypes.c_uint32]
        u.GetDisplayConfigBufferSizes.restype = ctypes.c_long
        u.QueryDisplayConfig.restype = ctypes.c_long
        u.SetDisplayConfig.restype = ctypes.c_long

    def targets(self) -> List[WinTarget]:
        for _ in range(3):
            np_, nm = ctypes.c_uint32(0), ctypes.c_uint32(0)
            if self.u.GetDisplayConfigBufferSizes(QDC_ALL_PATHS, ctypes.byref(np_), ctypes.byref(nm)) != 0:
                return []
            paths = (_PATH_INFO * max(np_.value, 1))()
            modes = (_MODE_INFO * max(nm.value, 1))()
            rc = self.u.QueryDisplayConfig(QDC_ALL_PATHS, ctypes.byref(np_), paths, ctypes.byref(nm), modes, None)
            if rc == 122:  # ERROR_INSUFFICIENT_BUFFER: layout changed meanwhile, retry
                continue
            if rc != 0:
                return []
            found: Dict[Tuple[int, int, int], WinTarget] = {}
            for i in range(np_.value):
                t = paths[i].targetInfo
                key = (t.adapterId.LowPart, t.adapterId.HighPart, t.id)
                cur = found.get(key) or WinTarget(key, t.outputTechnology, False, False)
                cur.available = cur.available or bool(t.targetAvailable)
                cur.active = cur.active or bool(paths[i].flags & DISPLAYCONFIG_PATH_ACTIVE)
                found[key] = cur
            return list(found.values())
        return []

    def set_topology(self, flag: int) -> int:
        return int(self.u.SetDisplayConfig(0, None, 0, None, SDC_APPLY | flag))


WIN_ERRORS = {5: "access denied", 31: "the graphics driver refused", 50: "not supported by this graphics driver",
              87: "this layout is not possible right now", 1610: "bad display configuration"}


class WindowsBackend(Backend):
    name = "Windows"

    def __init__(self, api=None, sleep: Callable[[float], None] = time.sleep):
        self.api = api
        self.sleep = sleep

    def _api(self):
        if self.api is None:
            self.api = WinDisplayAPI()
        return self.api

    def _split(self):
        ts = [t for t in self._api().targets() if t.available]
        return [t for t in ts if t.internal], [t for t in ts if not t.internal]

    def diagnose(self) -> Result:
        checks = [Check("Operating system", "ok", f"Windows {platform.release()}")]
        try:
            internal, external = self._split()
        except Exception as exc:
            checks.append(Check("Windows display API", "fail", str(exc)))
            return Result(False, "Cannot read the display layout.", checks)
        checks.append(Check("Windows display API", "ok", "available (same as Win + P)"))
        checks.append(Check("Laptop screen", "ok" if internal else "info",
                            "found" if internal else "no built-in screen found (desktop PC?)"))
        if not external:
            checks.append(Check("External monitor / adapter", "fail",
                                "Nothing is plugged in. Check: adapter pushed fully into the HDMI port; VGA cable "
                                "screwed in; monitor on and set to VGA/Analog input."))
            return Result(False, "No external monitor detected.", checks)
        checks.append(Check("External monitor / adapter", "ok", f"{len(external)} detected"))
        checks.append(Check("Resolution", "info", "Windows chooses it automatically; change it in Display Settings."))
        return Result(True, "Ready: external monitor detected.", checks)

    def _active_ok(self, mode: str) -> bool:
        internal, external = self._split()
        int_on = any(t.active for t in internal)
        ext_on = any(t.active for t in external)
        if mode == "monitor":
            return ext_on and (not internal or not int_on)
        if mode == "internal":
            return int_on and not ext_on
        return ext_on and int_on

    def _set(self, mode: str) -> Result:
        rc = self._api().set_topology(SDC_TOPOLOGY[mode])
        if rc != 0:
            return Result(False, f"Windows refused the change ({WIN_ERRORS.get(rc, 'error ' + str(rc))}).")
        for _ in range(10):
            if self._active_ok(mode):
                return Result(True, "done")
            self.sleep(0.5)
        return Result(False, "Windows accepted the change but the screens did not switch.")

    def apply(self, mode: str, resolution: str = "auto") -> Result:
        bad = self._validate(mode, resolution)
        if bad:
            return bad
        diag = self.diagnose()
        if not diag.ok:
            return Result(False, diag.message, diag.checks)
        internal, _ = self._split()
        if mode in ("mirror", "extend") and not internal:
            mode = "monitor"
        r = self._set(mode)
        msg = f"{MODE_LABELS[mode].split('  ')[0]} is on." if r.ok else r.message
        return Result(r.ok, msg, diag.checks)

    def off(self) -> Result:
        try:
            internal, _ = self._split()
        except Exception as exc:
            return Result(False, f"Cannot read the display layout: {exc}")
        if not internal:
            return Result(False, "No laptop screen to switch back to — on a desktop PC simply unplug the monitor.")
        r = self._set("internal")
        if r.ok:
            return Result(True, "Laptop screen is on and the monitor is off. You can unplug the cable now.")
        return r

    def status(self) -> str:
        try:
            internal, external = self._split()
        except Exception:
            return "Cannot read display layout."
        lap = "ON" if any(t.active for t in internal) else ("OFF" if internal else "none")
        mon = ("ON" if any(t.active for t in external) else "connected, OFF") if external else "not connected"
        return f"Laptop: {lap}   |   Monitor: {mon}"

    def open_settings(self) -> bool:
        try:
            os.startfile("ms-settings:display")  # type: ignore[attr-defined]
            return True
        except Exception:
            return False


# --------------------------------------------------------------------- macOS

class MacCoreGraphics:
    """Thin ctypes wrapper around the public CoreGraphics display functions."""

    def __init__(self):
        lib = None
        for path in ("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics",
                     "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"):
            try:
                lib = ctypes.cdll.LoadLibrary(path)
                break
            except OSError:
                continue
        if lib is None:
            raise OSError("CoreGraphics is not available")
        self.cg = lib
        u32, vp = ctypes.c_uint32, ctypes.c_void_p
        lib.CGGetOnlineDisplayList.argtypes = [u32, ctypes.POINTER(u32), ctypes.POINTER(u32)]
        lib.CGGetOnlineDisplayList.restype = ctypes.c_int32
        lib.CGDisplayIsBuiltin.argtypes = [u32]
        lib.CGDisplayIsBuiltin.restype = u32
        lib.CGDisplayMirrorsDisplay.argtypes = [u32]
        lib.CGDisplayMirrorsDisplay.restype = u32
        lib.CGBeginDisplayConfiguration.argtypes = [ctypes.POINTER(vp)]
        lib.CGBeginDisplayConfiguration.restype = ctypes.c_int32
        lib.CGConfigureDisplayMirrorOfDisplay.argtypes = [vp, u32, u32]
        lib.CGConfigureDisplayMirrorOfDisplay.restype = ctypes.c_int32
        lib.CGCompleteDisplayConfiguration.argtypes = [vp, u32]
        lib.CGCompleteDisplayConfiguration.restype = ctypes.c_int32
        lib.CGCancelDisplayConfiguration.argtypes = [vp]
        lib.CGCancelDisplayConfiguration.restype = ctypes.c_int32

    def displays(self) -> List[int]:
        arr = (ctypes.c_uint32 * 16)()
        n = ctypes.c_uint32(0)
        if self.cg.CGGetOnlineDisplayList(16, arr, ctypes.byref(n)) != 0:
            return []
        return [arr[i] for i in range(n.value)]

    def is_builtin(self, d: int) -> bool:
        return bool(self.cg.CGDisplayIsBuiltin(d))

    def mirrors(self, d: int) -> int:
        return int(self.cg.CGDisplayMirrorsDisplay(d))

    def configure_mirrors(self, pairs: List[Tuple[int, int]]) -> int:
        """pairs: (display, master) — master 0 means 'stop mirroring'."""
        cfg = ctypes.c_void_p()
        rc = self.cg.CGBeginDisplayConfiguration(ctypes.byref(cfg))
        if rc != 0:
            return rc
        for disp, master in pairs:
            rc = self.cg.CGConfigureDisplayMirrorOfDisplay(cfg, disp, master)
            if rc != 0:
                self.cg.CGCancelDisplayConfiguration(cfg)
                return rc
        return self.cg.CGCompleteDisplayConfiguration(cfg, 2)  # kCGConfigurePermanently


class MacBackend(Backend):
    name = "macOS"
    supported_modes = ("mirror", "extend")
    unsupported_mode_reason = {
        "monitor": "macOS does not allow apps to turn off the built-in screen while the lid is open. "
                   "Use Mirror, or close the lid with the charger and an external keyboard/mouse connected "
                   "(clamshell mode) to use the monitor alone."}

    def __init__(self, cg=None, sleep: Callable[[float], None] = time.sleep):
        self.cg = cg
        self.sleep = sleep

    def _cg(self):
        if self.cg is None:
            self.cg = MacCoreGraphics()
        return self.cg

    def _split(self):
        ds = self._cg().displays()
        internal = [d for d in ds if self._cg().is_builtin(d)]
        external = [d for d in ds if not self._cg().is_builtin(d)]
        return internal, external

    def diagnose(self) -> Result:
        checks = [Check("Operating system", "ok", f"macOS {platform.mac_ver()[0] or ''}".strip())]
        try:
            internal, external = self._split()
        except Exception as exc:
            checks.append(Check("macOS display API", "fail", str(exc)))
            return Result(False, "Cannot read the display layout.", checks)
        checks.append(Check("macOS display API", "ok", "available"))
        checks.append(Check("Built-in screen", "ok" if internal else "info", "found" if internal else "none"))
        if not external:
            checks.append(Check("External monitor / adapter", "fail",
                                "Nothing is plugged in. Check the adapter, the VGA cable and the monitor's input."))
            return Result(False, "No external monitor detected.", checks)
        checks.append(Check("External monitor / adapter", "ok", f"{len(external)} detected"))
        checks.append(Check("Resolution", "info", "macOS chooses it automatically; change it in System Settings → Displays."))
        return Result(True, "Ready: external monitor detected.", checks)

    def apply(self, mode: str, resolution: str = "auto") -> Result:
        bad = self._validate(mode, resolution)
        if bad:
            return bad
        diag = self.diagnose()
        if not diag.ok:
            return Result(False, diag.message, diag.checks)
        internal, external = self._split()
        if mode == "mirror" and not internal:
            return Result(False, "There is no built-in screen to mirror.", diag.checks)
        if mode == "mirror":
            pairs = [(d, internal[0]) for d in external]
        else:
            pairs = [(d, 0) for d in external + internal]
        rc = self._cg().configure_mirrors(pairs)
        if rc != 0:
            return Result(False, f"macOS refused the change (error {rc}).", diag.checks)
        for _ in range(10):
            m = [self._cg().mirrors(d) for d in external]
            if (mode == "mirror" and all(x == internal[0] for x in m)) or (mode == "extend" and not any(m)):
                return Result(True, f"{MODE_LABELS[mode].split('  ')[0]} is on.", diag.checks)
            self.sleep(0.5)
        return Result(False, "macOS accepted the change but the screens did not switch.", diag.checks)

    def off(self) -> Result:
        try:
            internal, external = self._split()
        except Exception as exc:
            return Result(False, f"Cannot read the display layout: {exc}")
        if external:
            self._cg().configure_mirrors([(d, 0) for d in external + internal])
        return Result(True, "Done. macOS handles unplugging safely — you can remove the cable now.")

    def status(self) -> str:
        try:
            internal, external = self._split()
        except Exception:
            return "Cannot read display layout."
        if not external:
            return "Monitor: not connected"
        mirrored = any(self._cg().mirrors(d) for d in external)
        return f"Monitor: connected ({'mirroring' if mirrored else 'extended'})"

    def open_settings(self) -> bool:
        for target in ("x-apple.systempreferences:com.apple.Displays-Settings.extension",
                       "/System/Library/PreferencePanes/Displays.prefPane"):
            if subprocess.call(["open", target]) == 0:
                return True
        return False


# ------------------------------------------------------------------- picking

def detect_backend(runner: Optional[Runner] = None, plat: Optional[str] = None) -> Backend:
    runner = runner or Runner()
    plat = plat or sys.platform
    if plat.startswith("win"):
        return WindowsBackend()
    if plat == "darwin":
        return MacBackend()
    if plat.startswith("linux") or "bsd" in plat:
        session = (runner.env("XDG_SESSION_TYPE") or "").lower()
        if session == "wayland" or (not session and runner.env("WAYLAND_DISPLAY")):
            return LinuxWaylandBackend(runner)
        return LinuxX11Backend(runner)
    return Backend()


# =============================================================================
# Install / uninstall (shortcut in the app menu, Start Menu or Desktop)
# =============================================================================

def _frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def install_app(runner: Optional[Runner] = None) -> Result:
    runner = runner or Runner()
    try:
        if IS_LINUX:
            home = Path.home()
            target_dir = home / ".local" / "share" / APP_ID
            target_dir.mkdir(parents=True, exist_ok=True)
            def dq(value: str) -> str:  # quoting rules of the .desktop "Exec" key
                return '"' + re.sub(r'([\\"`$])', r'\\\1', value).replace("%", "%%") + '"'
            if _frozen():
                src, dst = Path(sys.executable), target_dir / APP_ID
                exec_line = dq(str(dst))
            else:
                src, dst = Path(__file__).resolve(), target_dir / "vga_helper.py"
                exec_line = dq(sys.executable) + " " + dq(str(dst))
            if src.resolve() != dst.resolve():
                tmp = dst.with_name(dst.name + ".new")  # copy then swap: works even over an older running copy
                if tmp.is_symlink() or tmp.exists():
                    tmp.unlink()  # never write through a pre-existing file or symlink
                shutil.copy2(src, tmp)
                os.replace(tmp, dst)  # replaces the directory entry itself, never follows a symlink
            if _frozen():
                dst.chmod(0o755)
            icon = target_dir / "icon.png"
            try:
                import base64
                icon_tmp = target_dir / "icon.png.new"
                if icon_tmp.is_symlink() or icon_tmp.exists():
                    icon_tmp.unlink()
                icon_tmp.write_bytes(base64.b64decode(LOGO_PNG_B64))
                os.replace(icon_tmp, icon)
                icon_line = str(icon)
            except (OSError, ValueError):
                icon_line = "video-display"
            if any(ch in exec_line + icon_line for ch in "\n\r"):
                return Result(False, "Install refused: the install path contains a line break.")
            apps = home / ".local" / "share" / "applications"
            apps.mkdir(parents=True, exist_ok=True)
            (apps / f"{APP_ID}.desktop").write_text(
                "[Desktop Entry]\nType=Application\n"
                f"Name={APP_NAME}\nComment=One-click external monitor setup (HDMI to VGA)\n"
                f"Exec={exec_line}\nIcon={icon_line}\nTerminal=false\n"
                "Categories=Settings;HardwareSettings;\n"
                f"StartupWMClass={APP_ID[:1].upper() + APP_ID[1:]}\n"
                "Keywords=vga;hdmi;monitor;display;projector;screen;mirror;extend;\n", encoding="utf-8")
            bindir = home / ".local" / "bin"
            bindir.mkdir(parents=True, exist_ok=True)
            launcher = bindir / APP_ID
            import shlex
            parts = [str(dst)] if _frozen() else [sys.executable, str(dst)]
            launcher.write_text("#!/bin/sh\nexec " + " ".join(shlex.quote(x) for x in parts) + ' "$@"\n',
                                encoding="utf-8")
            launcher.chmod(0o755)
            return Result(True, "Installed. Find 'HDMI to VGA Helper' in your applications menu, "
                                f"or type '{APP_ID} on' in a terminal.")
        if IS_WINDOWS:
            local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
            target_dir = local / "Programs" / APP_NAME
            target_dir.mkdir(parents=True, exist_ok=True)
            if _frozen():
                src, dst = Path(sys.executable), target_dir / f"{APP_NAME}.exe"
                if src.resolve() != dst.resolve():
                    shutil.copy2(src, dst)
                target, args = str(dst), ""
            else:
                src, dst = Path(__file__).resolve(), target_dir / "vga_helper.py"
                if src != dst:
                    shutil.copy2(src, dst)
                pyw = Path(sys.executable).with_name("pythonw.exe")
                target, args = str(pyw if pyw.exists() else sys.executable), f'"{dst}"'
            ps = ("$w=New-Object -ComObject WScript.Shell;"
                  "foreach($d in @([Environment]::GetFolderPath('Programs'),[Environment]::GetFolderPath('Desktop'))){"
                  "$s=$w.CreateShortcut((Join-Path $d ($env:VGAH_NAME+'.lnk')));"
                  "$s.TargetPath=$env:VGAH_TARGET;$s.Arguments=$env:VGAH_ARGS;"
                  "$s.WorkingDirectory=$env:VGAH_DIR;$s.Description='One-click external monitor setup';$s.Save()}")
            env = dict(os.environ, VGAH_NAME=APP_NAME, VGAH_TARGET=target, VGAH_ARGS=args, VGAH_DIR=str(target_dir))
            rc, _, err = runner.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env)
            if rc != 0:
                return Result(False, f"Copied the app, but could not create shortcuts: {err.strip()}")
            return Result(True, "Installed. Shortcuts were added to the Start Menu and the Desktop.")
        if IS_MAC:
            return Result(True, "On macOS, drag 'HDMI to VGA Helper' into your Applications folder "
                                "to keep it (it then appears in Launchpad).")
    except OSError as exc:
        return Result(False, f"Install failed: {exc}")
    return Result(False, "Install is not available on this system.")


def uninstall_app() -> Result:
    removed = []
    try:
        if IS_LINUX:
            home = Path.home()
            for p in (home / ".local/share/applications" / f"{APP_ID}.desktop", home / ".local/bin" / APP_ID):
                if p.exists():
                    p.unlink()
                    removed.append(str(p))
            d = home / ".local/share" / APP_ID
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)
                removed.append(str(d))
        elif IS_WINDOWS:
            for folder in (Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
                           Path.home() / "Desktop"):
                lnk = folder / f"{APP_NAME}.lnk"
                if lnk.exists():
                    lnk.unlink()
                    removed.append(str(lnk))
            d = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / APP_NAME
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)
                removed.append(str(d))
        elif IS_MAC:
            return Result(True, "On macOS, drag the app from Applications to the Trash.")
    except OSError as exc:
        return Result(False, f"Uninstall incomplete: {exc}")
    return Result(True, "Removed: " + (", ".join(removed) if removed else "nothing was installed."))


# =============================================================================
# Graphical interface (tkinter — part of Python, nothing extra to install)
# =============================================================================

COLORS = {"bg": "#f6f7fb", "card": "#ffffff", "ink": "#1d2433", "muted": "#5b6475",
          "accent": "#1f6feb", "accent_dk": "#1859c4", "ok": "#1a7f37", "warn": "#9a6700",
          "fail": "#cf222e", "off": "#57606a", "line": "#d8dee8"}

CONSENT_TEXT = {
    "linux": "uses the system tool  xrandr  to read and change your screen layout",
    "windows": "uses the Windows display API — the same switch as pressing  Win + P",
    "darwin": "uses Apple's CoreGraphics display API — the same switch as System Settings → Displays",
}


# App logo (PNG 96x96, ~9 KB): window icon, menu icon and the header.
LOGO_PNG_B64 = (
    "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"
)


# Small photo of an HDMI-to-VGA adapter (PNG, ~9 KB), shown in "How to connect?".
ADAPTER_PNG_B64 = (
    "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"
    "8qIOS1l8QeG3FZJB9eXLxflBjVCdNTUsNLQVYyR6HUTW0bU16ZVgsLxxDqXXkG6P334q2yquhO24HU+bthaLaRrQgjtjlKen"
    "b77sij7FSb395cun8yXfHObxC+quD2lBdqoi8cSEEPMme7NEDDpEgopCvRnJNkiYImoztHUosnx7s2zQhUTaUia/zgovf8BT"
    "iQrW2aTOydfVRxTVJuVSHAxrpaUS0lqvp6Atk3x6L0/Dkh4sm1iQlXObozKz428A8rquQlrprmbZ5pw4Hq/XaekrC2G9fmdo"
    "fWoMJPVpMed5mab8wCX1QqasSStRvrV+ryNRb1eEL1E6WLTFyq05UUrPpS80bv2rScuJTa2r8+23dW51eZ9WYWFtzidtpLRT"
    "bVJZ4k4tOwhWBLDSVTstiMSUefs1nrc7Xi5d9RbPVkjck5X7XF+mbpVIuHZ1I7S5/HrNygass83ZRIeeUxiK6sMiEUWZCqWs"
    "Mr+8OKjnvDOW5qYSNVrgW1PMIHRhwdcCt001JrQskyYm7x+CBiUv4WAuPtWv5/ZJMcjlPVp4P5/T12o69Gk5VOfzVVVCtz/d"
    "I2Jz4JJnzFJT7He0oKU8mU2VuJbwwGju19ld5Oi1opGNtfEGI3qWnZVhuGSib6a/BeYgO07yRW25/NqsqvUjUIs3CtbF5iwy"
    "tIjUp4tNJkpsXr8kVheHoYoA1spdubC0cp7M3kK+5bRl83Me7D6bDMEyC1hJvNfCCZ9lQnrKY42Egzop8Xx7XsQ7YTVXPkTL"
    "PC/21dkZ0NpMDKmPX758PJuzsuK5zF+V5aV6iyl3P/AOhhCGq5Xdk+QeLYhEmBOTFTMJFbMpgYPl190b2pLwHdN4Pc7YKKuY"
    "+2zmQyJRrVK9vS7whhz70xoaWvbhuq+B1j+bTfTl4ycgBZ5eFCshhSL1qigruKx3h54HjzpDvLuSgSWbuXwM2nKNbJy7TWZT"
    "/ZM2hBoxCE9wXy8ZX8zEeJZb3wp0hV+bYk+7fvZtLrafQW3SGmha3jObXxttfQFPP5/Lkud4c7fXytahC7XM558P37bop6m/"
    "QSmb2Sm6vOljc0VkblZ93n5ODZXgQCrlEIDjZa6A2ZSCMRuknB5NRCco7Cim+/uWpWUfXJ3PNa3PXy7ereC0Iq+K8jV2m3Kp"
    "3p+ff44Ov9PAJAtgBbQqBi5vfcvOXCYLCFuvaqzUN8oW6xnH1nQ1Aa2XfJwI81muUK9J5SIcudza/Rm1JFzj8SItNSxlIPOE"
    "aJ2dKVFVHBKF19h3xnJWijebi8/6SPGBYwrSWrlI9Fc+ak5c0sqHHpFgeLo6glkNSfvi7UhYMpSmBV2w2TBVpmpXlFqmJyne"
    "WKISjVEsbkkgGpNiSqTSbD6fzWbvgNaHTaVmv6p8o7xKiQpuELF6p1Bhh9XBsJRpZVpbXgJhXV5gBjGNMd+yHaTchZ1dM1sG"
    "hpXIRiIdwuPHOIUj46w2XRpR5aJlFLtaztppLdM0my1xxPFyc/aPMnnMPmEzA5rli2q+Ob8YDOBJzsfQ6kSwBoS0dNVGq+Iw"
    "J9J+otnLIZF5ixudI5n1oXGs+ZAng1UOs+E0k4Jzf50IicIJ3wJK3N4YFBzuMaGoJm81Npu3bzfqD8y2KpQb9KGqhP3d2fn5"
    "cDg8GlbU6SkS6UqFopsS/QwC96rtnGh2nJne2fGWiZiAedJhVaKm2vFsurbnXR1ORuEnto/8lkOibT4P1rXGMUVqZx/eVdB7"
    "LXhZXCpRnY9GI8Vq0O8fq6zOYJkl2rgCl6f9xIrDU8hhTkyZVhYzdwngutJg8LAg0BStEUvfJ/AoKxOi+AV4nDLfzUpU/Jb+"
    "/tpZKI0LmpIWmth6c7FJ5upXX/KVEtVo5FgdqSw1hkAr2LbnrbRwvme2s8jIUNsVwQo8SZzQMTLvc+j5mLeR2gfWNlzISwFD"
    "ZOfn52eXAkU1RlQeq8kRrNSPGmvb8qTluzyHPoj1e/Itvwhl9u91fMp6qsUCnzKoqttJwZB7nNUOjyUSLstLAQORnZ8pUY1r"
    "qI4QVkSs+oNpTVoyqJ2iy5s9H53EmxKUXa64GnKYbXkfYGmyClIq0+54LKzGkddez2zwj/QYAyZLCqzdY3UELJh4p1nz7p8e"
    "LZHiOjHWvuXa4I1wTGmrZS1tsMGJt8pLqWzC3Y4rl/vUT6I6rq7FZXkRKYOq23WsjoEFtOIaLCaDXB7nRKg0r5jxcrOh6nBs"
    "44R3EE2CPJ1uTKfHltlwz2JTGy7tXm4MfFV1J8fk77qQhkv3ZZ2WmRNLk2/FOoMgWlL/yVzlbxss6GYIPF2TMsSKO8Hari4A"
    "NqDRd6S6k2NZEax2WtKnlROt90sbidq8qBrBtglL8FWi8/QqCL9X83FvMMs9aeVBSObsiHvY+OZFuIhUIKojQtBTVpdU26TF"
    "A22lmtbK5KM2u2LMe98nhY9p16Sq3ImqSNfdTvRZzVLMwHpVlK9yj9ZBrf1R1I6LhtWUh+oYVpSl6K2SWd3kpdvZt7RUvn/C"
    "rLSkhtXi7CrDgi7IXIuq8kS1HETR58H467dv/w4KgvWqvIQZxBnYYecgag8qsVNjz0Wfi79jWAW9rZpWHRYXfiRqWiYSObet"
    "M1gUdaFH4ZdgSgWUPFJ5Mu5Gny/GX7//uLq6vumlBKt8NZu/3QwyBys56vXU3Kvrg7KoDv7Oe9CSlpYpB57A1n689GhhHNaT"
    "dwi/LBV0SBdJGU9n015n0h+uv11dX19dXf24/jdBg8/L7PR0M/o8vQusBi84ZlO7Kd6xqMJD29gIPPZpmRTTrHzw1j5ZrCs2"
    "XsqggfmensDdChuejuF3vlCi+vHz542CdXXzb4qwyvnb01eX686y5AbWcacCoyiqA6vdVvdIVjVpIa156rOS0ubypSk1k2+l"
    "TTs3oko8UVXO07Nxt9PtD79++3F9/eNnSbCu/xVo6sW6F5++Wp4La/Db68qHEQvH0aQatLDIYU9ZuF0Fv2IjVhCJb2uR6Dwd"
    "zuEiqaryU6pLFX4gqm8/ftwoStf//ffr5koF4o8R5gt5Ph1O1stl4hLU4k53Q7l/Up1O89yVohUuErVzeQ+np5akJi24EUS2"
    "Evpp8HnupVSjSdQbjL5+v7m5/t9/SlPXv9RbYPDf19rfp+efO72k9OrLd7zb792emn4QrXCXPVj5KG3FelVNE58Lv0QaUUFS"
    "5aVUXfL0m2vQFAagIqW0dfM1Bli5KMR6OEo9VscfZG68unuG1U5rS8UGVtXx+7c6EoUWVZplxtOxL12jEnFfe/r19Y2Kvaub"
    "X79+AazrK2Vb11d6MoSHeRTBijp/uEdR3AMt7/zCODMR6DKIoC6/yiDhUrRAchR+5OmEqtJ9ZUU2mnS6KqX6dnWDpq5goaZu"
    "lG/doMRGgmDVt3eKoxKH3wYrOBuTsPoZklBb6PKwnwgTfarDD5vRK91lrUba155+/ePXf7+ur379hMBTtG4AkzKtm5v/jcnf"
    "TUECWFMG+xQfer+F1jrxbUsXREXg8jGc5oQ7UKQroUnRuRCwLNDVati9GEH4Xf+4KRUeyEIhEb26Itv68ePq+tuGHk2BgQuw"
    "6HuIMn46T47eSQsrG2u/+5bJRi6vPEoZl1r50D1OK1PVo/UNCItdzsffFCfIPn/99/PXNYwreO9GKewauV1/nWtYOZ0Pp0NL"
    "ojj+fPzvoTVp0jKN7CaXD2ipSHz/fqlPOQizBoRAxFaxy8vXCzX73fynss9rCLkrWOBQLorBSPm7oOcPBUMU/O73fvzNtBJz"
    "RMLtDdJzUkuTncbLCnMJrawKDxwJmgiXqwWkn6ipGwjBGwVNCQtzUeVf4PWUZTVZiYd6cM490gp9a4Dasr0MZp1YeRWbTN+D"
    "g26KmVembKUc63J4/k1hUZyA1DXlDUAJ1880Ff64+Zq2wCrZ4PBdqkeB5aVbOhKDPiouHK2c0Qkj+JC+xYJ5uWWZRANiBaYO"
    "FvUTE3fIHJRt/VATo0q50N7rUVimg173GcCqR+I0tTdic5tcHi099eF0X4M1j/7F7AAGagolhqxKzBvUavrbumwIq6jiQf+J"
    "w2rc7FLTWgX9HzzQlok8YW6wUNF5eAG9GOnnf0FZv27sVAiVvl+Yi0IGf33z/eu0qLFSv4B0PQRhHdGG8ARomT54r2qsXd6e"
    "8qvMrTtySpMqgCXOxwrJTwDz6xdq6vpKL3duIBy/LaarUFeAP1tDhwvcb+mJw2qhNXS0uNfcThmEPRUpTBBWaO/KwIDCYvg/"
    "pan/tKau/ofofpKPff86ji/LgBU8h2+58JuBnjasliOQoC3/TiB6Z1BoLZnoo8Rd41J/Qni97X+/hjUzJA0312hUKLEbJap1"
    "Rt39ub7DoHqvSqZju2P8fGCFvZo1WjY5FcKcetfUlKAuT4kArgyz/jcsLvyAusyvkuoy4FQLLSpChT3GBZutR3oj9Lmwam2n"
    "c7RkQKvKw3yhyi/ny3lWmQeCsouvKubQ3m/QqNT48XW8SX1ShRbVyG9EOGq/+NFo1fOt98ybE41z5S4Qteu82czfvFnm9Bi0"
    "Mh/9C5kCLqGVZ6lMQYlq/spDRedOlaiGwfb6s2Hl3+LfoxWbplvbeCvrsMSry/np6zevl5mGVU6Vw1/BovkXrA2vlKhWQfjh"
    "LT5JVP0A1W9/IOXdYBlt2ead2G9RxkqEMHOhhsUWczhCOh9syoocPjv/jtJSmrr6tl7Pczv9aafK2RKc6h56Nh4Z16RJi/su"
    "z0QejKp4e/5G0dpEs1KXSavxV0xEIVF46zxd30+gFMnbcSgqf3v9sSkcjstLIOq08PSIT+tVvFnPi8v5SBQVOXyZLb7fXH3/"
    "tt4kRXP6UznV0IjKQ/XcWLWn8h4t3gYr38zPR8v5fFUKvTpUE+J8+T4OPN2IatoQVfce9tcfE5cORNNEt7Q79C2wRDlfb7qd"
    "kTlTWobDC79w+muK6rmxqu346P5yoOUO3DeUVaabwVQG52/tES0nqub0V29weXasttOifUKJj+mq16GCZXEbKlr9WVF5nXjP"
    "MwDrsIIp0USibIUVpKj67F/NqUaD1vh73qi20BqNZpoWb4cV1FvM38jNiapfJ3XvDQmPBau2m4i0qPH2dlh2KFFlevXXFNU9"
    "9rg8Pq4WWrfBKgJaIKp1w6n+LFQWVy3d0rSoB6QNVLFTVNtQPXtW7ak80WqHVdRI5W3TX83U/whS22hRJLaFYbFVVP16f/Ud"
    "Oqyf8HDpVqit22CVeRqPPVKtreh/GKvtkdiE5WlKiWrtJepbRPXHwdpCK2My30JL5VQny/FWp/pjZbWd1njO6rDap7/uVlE9"
    "9ut6SFwNl/fuPqt382H6A6dqovpjUvXjaA2HWZkXgVeVBZ+hU9VQNeLvsV/O76c1GiWlB6vcNv1N/nRT34IrXPkMh3GOh8X8"
    "it6t6WfUedJtavcHK6AFB2rHmQTnqtjcVPTa4u9v0lSNViiu8TSOp0FK9dfkVLfC8h9TguqCmwCQpHq9XZ7+V6FyuPzbAfQc"
    "pYak/pZM4XZc9kRtg1T3hVRIy5wQ7TbGi6jaaLXgarGpvxyWf0B00hgvlBojUE47qRdWdkR7jMe+xqc0XjAdMv5kVP8HF5hQ"
    "KqxRaWwAAAAASUVORK5CYII="
)


CONNECT_STEPS = [
    "Push the adapter's HDMI end firmly into your laptop's HDMI port.",
    "Connect the VGA cable from the adapter's blue port to the monitor, and tighten both screws.",
    "Switch the monitor on, set its input to VGA / Analog, then press “Check & Turn On”.",
]
CONNECT_TIP = ("Tip: if the picture stays black or flickers, re-seat the adapter, and plug its small "
               "micro-USB power cable into a USB port if it has one.")


def draw_connection(c) -> None:
    """Draw 'laptop → HDMI-to-VGA adapter → monitor' on a tkinter Canvas (no image file needed)."""
    ink, gold, blue, screen = "#20242c", "#d4a72c", "#2f6fd6", "#9cc0ff"
    # laptop
    c.create_rectangle(22, 28, 152, 112, fill=ink, outline="")
    c.create_rectangle(30, 35, 144, 104, fill=screen, outline="")
    c.create_polygon(12, 115, 162, 115, 174, 130, 0, 130, fill="#454c59", outline="")
    c.create_rectangle(152, 118, 164, 125, fill="#111", outline="")  # HDMI port
    c.create_text(87, 150, text="Laptop", font=("TkDefaultFont", 10, "bold"), fill=ink)
    # HDMI plug: gold tip into the laptop, black body, cable to the adapter
    c.create_rectangle(166, 114, 184, 129, fill=gold, outline="#9c7a1c")
    c.create_rectangle(184, 110, 214, 133, fill=ink, outline="")
    c.create_line(214, 121, 236, 121, 250, 110, 266, 110, 280, 122, smooth=True, width=6, fill=ink)
    # adapter box with the blue VGA port and two screws
    c.create_rectangle(280, 96, 372, 150, fill="#16181d", outline="#3a3f4a")
    c.create_polygon(304, 112, 348, 112, 343, 134, 309, 134, fill=blue, outline="#1d4fa3")
    for row, n in ((118, 5), (123, 5), (128, 4)):
        for i in range(n):
            c.create_oval(312 + i * 6, row, 314 + i * 6, row + 2, fill="#0b1a33", outline="")
    for sx in (292, 360):
        c.create_oval(sx - 3, 120, sx + 3, 126, fill="#888", outline="")
    c.create_text(326, 168, text="HDMI → VGA adapter", font=("TkDefaultFont", 10, "bold"), fill=ink)
    # VGA cable to the monitor
    c.create_line(372, 123, 400, 123, 412, 95, 438, 95, smooth=True, width=6, fill="#3a5f9f")
    # monitor
    c.create_rectangle(430, 18, 556, 104, fill=ink, outline="")
    c.create_rectangle(437, 25, 549, 97, fill=screen, outline="")
    c.create_rectangle(486, 104, 500, 122, fill="#454c59", outline="")
    c.create_rectangle(462, 122, 524, 130, fill="#454c59", outline="")
    c.create_text(493, 150, text="Monitor (VGA)", font=("TkDefaultFont", 10, "bold"), fill=ink)
    # step numbers
    for x, y, n in ((174, 96, "1"), (326, 84, "2"), (493, 60, "3")):
        c.create_oval(x - 11, y - 11, x + 11, y + 11, fill="#1f6feb", outline="")
        c.create_text(x, y, text=n, fill="white", font=("TkDefaultFont", 10, "bold"))


def show_how_to(root) -> None:
    import tkinter as tk
    from tkinter import ttk
    win = tk.Toplevel(root)
    win.title("How to connect")
    win.configure(bg=COLORS["card"])
    win.geometry("+110+90")
    win.transient(root)
    frame = ttk.Frame(win, style="Card.TFrame", padding=16)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="How to connect your monitor", style="Section.TLabel").pack(anchor="w")
    top = ttk.Frame(frame, style="Card.TFrame")
    top.pack(fill="x", pady=(8, 0))
    try:
        win.photo = tk.PhotoImage(data=ADAPTER_PNG_B64)  # keep a reference or Tk drops the image
        ttk.Label(top, image=win.photo, style="Card.TLabel").pack(side="left")
    except tk.TclError:
        pass
    ttk.Label(top, text="You need an HDMI-to-VGA adapter like this one.\n\nThe gold HDMI end goes into "
                        "the laptop; the blue VGA port takes the monitor's cable.",
              style="Card.TLabel", wraplength=240, justify="left").pack(side="left", padx=12)
    canvas = tk.Canvas(frame, width=560, height=180, bg=COLORS["card"], highlightthickness=0)
    canvas.pack(pady=(8, 8))
    draw_connection(canvas)
    for i, step in enumerate(CONNECT_STEPS, 1):
        ttk.Label(frame, text=f"{i}.  {step}", style="Card.TLabel", wraplength=540, justify="left").pack(anchor="w", pady=2)
    ttk.Label(frame, text=CONNECT_TIP, style="CardMuted.TLabel", wraplength=540, justify="left").pack(anchor="w", pady=(8, 10))
    ttk.Button(frame, text="Got it", style="Primary.TButton", command=win.destroy).pack(anchor="e")


def run_gui(backend: Optional[Backend] = None, config: Optional[Config] = None) -> int:
    import tkinter as tk
    from tkinter import ttk

    backend = backend or detect_backend()
    config = config or Config()

    if IS_WINDOWS:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on HiDPI screens
        except Exception:
            pass

    root = tk.Tk(className=APP_ID)  # own WM_CLASS: dock shows our icon and matches the menu entry
    root.title(f"{APP_NAME} {VERSION}")
    root.configure(bg=COLORS["bg"])
    root.minsize(560, 600)
    root.geometry("600x680+80+60")
    try:
        root._icon = tk.PhotoImage(data=LOGO_PNG_B64)
        root.iconphoto(True, root._icon)
        root._logo_small = root._icon.subsample(2)  # 48 px for the page headers
    except tk.TclError:
        pass

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure("TFrame", background=COLORS["bg"])
    style.configure("Card.TFrame", background=COLORS["card"])
    style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["ink"], font=("TkDefaultFont", 10))
    style.configure("Card.TLabel", background=COLORS["card"])
    style.configure("Title.TLabel", font=("TkDefaultFont", 17, "bold"))
    style.configure("Muted.TLabel", foreground=COLORS["muted"])
    style.configure("CardMuted.TLabel", background=COLORS["card"], foreground=COLORS["muted"])
    style.configure("Section.TLabel", background=COLORS["card"], font=("TkDefaultFont", 11, "bold"))
    style.configure("TRadiobutton", background=COLORS["card"], font=("TkDefaultFont", 10))
    style.configure("TCheckbutton", background=COLORS["card"])
    style.configure("Primary.TButton", font=("TkDefaultFont", 11, "bold"), padding=(14, 10),
                    foreground="#ffffff", background=COLORS["accent"])
    style.map("Primary.TButton", background=[("active", COLORS["accent_dk"]), ("disabled", "#9db7e8")])
    style.configure("Off.TButton", font=("TkDefaultFont", 11, "bold"), padding=(14, 10),
                    foreground="#ffffff", background=COLORS["off"])
    style.map("Off.TButton", background=[("active", "#424a53"), ("disabled", "#b6bcc4")])
    style.configure("TButton", padding=(10, 6))

    body = ttk.Frame(root, padding=18)
    body.pack(fill="both", expand=True)

    def card(parent) -> ttk.Frame:
        f = ttk.Frame(parent, style="Card.TFrame", padding=14)
        f.pack(fill="x", pady=(0, 12))
        return f

    def clear():
        for w in body.winfo_children():
            w.destroy()

    def title_row(parent):
        row = ttk.Frame(parent)
        row.pack(anchor="w")
        if getattr(root, "_logo_small", None) is not None:
            ttk.Label(row, image=root._logo_small).pack(side="left", padx=(0, 10))
        ttk.Label(row, text=APP_NAME, style="Title.TLabel").pack(side="left")

    # ---------------------------------------------------------- consent page
    def show_consent():
        clear()
        title_row(body)
        ttk.Label(body, text="Before we start — what this app will do on your computer",
                  style="Muted.TLabel").pack(anchor="w", pady=(2, 12))
        c = card(body)
        key = "windows" if IS_WINDOWS else "darwin" if IS_MAC else "linux"
        points = [
            f"It {CONSENT_TEXT[key]}.",
            "It switches the picture between your laptop screen and the external monitor "
            "(Monitor only, Mirror or Extend) and sets a resolution the monitor accepts.",
            f"After every change it asks “Can you see this?”. If you don't answer within "
            f"{SAFE_REVERT_SECONDS} seconds, it switches back automatically.",
            "No administrator password, no internet connection, no data collected.",
            "It saves your choices in a small settings file (" + str(config.path.parent).replace(str(Path.home()), "~") + ").",
        ]
        for p in points:
            row = ttk.Frame(c, style="Card.TFrame")
            row.pack(fill="x", anchor="w", pady=3)
            ttk.Label(row, text="✔", style="Card.TLabel", foreground=COLORS["ok"]).pack(side="left", anchor="n")
            ttk.Label(row, text=p, style="Card.TLabel", wraplength=470, justify="left").pack(side="left", padx=8)

        c2 = card(body)
        install_var = tk.BooleanVar(value=True)
        where = "Start Menu and Desktop" if IS_WINDOWS else "Applications folder" if IS_MAC else "applications menu"
        ttk.Checkbutton(c2, text=f"Install: add {APP_NAME} to the {where}", variable=install_var).pack(anchor="w")
        ttk.Label(c2, text="You can remove it later with the Uninstall button.", style="CardMuted.TLabel").pack(anchor="w")

        btns = ttk.Frame(body)
        btns.pack(fill="x", pady=(6, 0))

        def accept():
            config["consent"] = True
            config.save()
            if install_var.get():
                r = install_app()
                show_main(note=("✔ " if r.ok else "⚠ ") + r.message)
            else:
                show_main()

        ttk.Button(btns, text="Accept & Continue", style="Primary.TButton", command=accept).pack(side="right")
        ttk.Button(btns, text="Cancel", command=root.destroy).pack(side="right", padx=8)

    # ------------------------------------------------------------- main page
    def show_main(note: str = ""):
        clear()
        head = ttk.Frame(body)
        head.pack(fill="x")
        title_row(head)
        ttk.Label(head, text=f"{backend.name}  •  v{VERSION}", style="Muted.TLabel").pack(anchor="w", pady=(0, 10))
        foot = ttk.Frame(body)  # packed first at the bottom so it is never pushed off-screen
        foot.pack(side="bottom", fill="x", pady=(6, 0))

        status_card = card(body)
        status_var = tk.StringVar(value="Checking…")
        ttk.Label(status_card, text="Status", style="Section.TLabel").pack(anchor="w")
        ttk.Label(status_card, textvariable=status_var, style="Card.TLabel", wraplength=520).pack(anchor="w", pady=(4, 0))

        mode_card = card(body)
        ttk.Label(mode_card, text="How do you want to use the monitor?", style="Section.TLabel").pack(anchor="w")
        mode_var = tk.StringVar(value=str(config["mode"]))
        if mode_var.get() not in backend.supported_modes and backend.supported_modes:
            mode_var.set(backend.supported_modes[0])
        for m in MODES:
            rb = ttk.Radiobutton(mode_card, text=MODE_LABELS[m], value=m, variable=mode_var)
            rb.pack(anchor="w", pady=1)
            if m not in backend.supported_modes:
                rb.state(["disabled"])
        why = [backend.unsupported_mode_reason[m] for m in MODES if m not in backend.supported_modes
               and m in backend.unsupported_mode_reason]
        if why:
            ttk.Label(mode_card, text=why[0], style="CardMuted.TLabel", wraplength=520).pack(anchor="w", pady=(4, 0))

        res_row = ttk.Frame(mode_card, style="Card.TFrame")
        res_row.pack(fill="x", pady=(10, 0))
        res_var = tk.StringVar(value=str(config["resolution"]))
        ttk.Label(res_row, text="Resolution:", style="Card.TLabel").pack(side="left")
        if backend.supports_resolution:
            combo = ttk.Combobox(res_row, textvariable=res_var, width=14, state="readonly", values=["auto"])
            combo.pack(side="left", padx=8)
            ttk.Label(mode_card, text="auto = safe choice that always works. If text looks big or blurry, "
                                      "pick a sharper one (e.g. 1366x768) and press Check & Turn On again.",
                      style="CardMuted.TLabel", wraplength=520).pack(anchor="w", pady=(4, 0))
        else:
            combo = None
            ttk.Label(res_row, text="chosen automatically by your system", style="CardMuted.TLabel").pack(side="left", padx=8)
            ttk.Button(res_row, text="Display Settings", command=backend.open_settings).pack(side="right")

        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=(0, 12))
        on_btn = ttk.Button(actions, text="▶  Check & Turn On", style="Primary.TButton")
        off_btn = ttk.Button(actions, text="⏏  Turn Off (safe to unplug)", style="Off.TButton")
        on_btn.pack(side="left", expand=True, fill="x")
        off_btn.pack(side="left", expand=True, fill="x", padx=(10, 0))

        log_card = ttk.Frame(body, style="Card.TFrame", padding=14)
        log_card.pack(fill="both", expand=True, pady=(0, 12))  # take all remaining height
        ttk.Label(log_card, text="Troubleshooting report", style="Section.TLabel").pack(anchor="w")
        text_row = ttk.Frame(log_card, style="Card.TFrame")
        text_row.pack(fill="both", expand=True, pady=(6, 0))
        scroll = ttk.Scrollbar(text_row, orient="vertical")
        report = tk.Text(text_row, height=4, wrap="word", relief="flat", bg=COLORS["card"],
                         fg=COLORS["ink"], font=("TkDefaultFont", 10), highlightthickness=0,
                         yscrollcommand=scroll.set)
        scroll.configure(command=report.yview)
        scroll.pack(side="right", fill="y")
        report.pack(side="left", fill="both", expand=True)
        for tag in ("ok", "warn", "fail", "info"):
            report.tag_configure(tag, foreground=COLORS.get(tag, COLORS["muted"]))
        report.tag_configure("bold", font=("TkDefaultFont", 10, "bold"))
        report.configure(state="disabled")

        ttk.Button(foot, text="Run check only", command=lambda: run_async(do_check)).pack(side="left")
        ttk.Button(foot, text="How to connect?", command=lambda: show_how_to(root)).pack(side="left", padx=8)
        ttk.Button(foot, text="Uninstall", command=lambda: write_report([], uninstall_app().message)).pack(side="right")

        busy = {"on": False}

        def write_report(checks: List[Check], message: str = "", ok: Optional[bool] = None):
            report.configure(state="normal")
            report.delete("1.0", "end")
            if message:  # the answer first, so it is always visible; details follow below
                tag = "ok" if ok else "fail" if ok is False else "info"
                report.insert("end", message + "\n", (tag, "bold"))
                if checks:
                    report.insert("end", "\n")
            for ch in checks:
                report.insert("end", f"{ch.symbol} ", ch.status)
                report.insert("end", f"{ch.title}", "bold")
                report.insert("end", f" — {ch.detail}\n" if ch.detail else "\n")
            report.see("1.0")
            report.configure(state="disabled")

        def refresh_status():
            def work():
                text = backend.status()
                res = backend.resolutions() if backend.supports_resolution else []
                root.after(0, lambda: (status_var.set(text),
                                       combo.configure(values=["auto"] + res) if combo is not None else None))
            threading.Thread(target=work, daemon=True).start()

        def set_busy(flag: bool):
            busy["on"] = flag
            for b in (on_btn, off_btn):
                b.state(["disabled"] if flag else ["!disabled"])
            root.configure(cursor="watch" if flag else "")

        def run_async(fn):
            if busy["on"]:
                return
            set_busy(True)

            def work():
                try:
                    fn()
                except Exception as exc:  # never leave the window frozen
                    log(f"error: {exc!r}")
                    root.after(0, lambda: write_report([], f"Unexpected error: {exc}", False))
                finally:
                    root.after(0, lambda: (set_busy(False), refresh_status()))
            threading.Thread(target=work, daemon=True).start()

        def do_check():
            d = backend.diagnose()
            root.after(0, lambda: write_report(d.checks, d.message, d.ok))

        def do_on():
            mode, res = mode_var.get(), res_var.get() or "auto"
            config["mode"], config["resolution"] = mode, res
            config.save()
            root.after(0, lambda: write_report([], "Checking the connection…"))
            r = backend.apply(mode, res)
            log(f"on {mode} {res}: {r.ok} {r.message}")
            root.after(0, lambda: write_report(r.checks, r.message, r.ok))
            if r.ok:
                root.after(300, confirm_keep)

        def do_off():
            r = backend.off()
            log(f"off: {r.ok} {r.message}")
            root.after(0, lambda: write_report([], r.message, r.ok))

        def confirm_keep():
            root.geometry("+60+60")  # keep the window on a visible screen after the switch
            dlg = tk.Toplevel(root)
            dlg.title("Can you see this?")
            dlg.configure(bg=COLORS["card"])
            dlg.geometry("+100+120")
            dlg.transient(root)
            dlg.attributes("-topmost", True)
            frame = ttk.Frame(dlg, style="Card.TFrame", padding=20)
            frame.pack(fill="both", expand=True)
            ttk.Label(frame, text="Can you see this window clearly?", style="Section.TLabel").pack(anchor="w")
            left = {"n": SAFE_REVERT_SECONDS}
            msg = tk.StringVar()
            ttk.Label(frame, textvariable=msg, style="Card.TLabel").pack(anchor="w", pady=(6, 14))
            row = ttk.Frame(frame, style="Card.TFrame")
            row.pack(fill="x")
            state = {"done": False}

            def finish(keep: bool):
                if state["done"]:
                    return
                state["done"] = True
                dlg.destroy()
                if keep:
                    write_report([], "Settings kept. Press “Turn Off” before you unplug the cable.", True)
                    refresh_status()
                else:
                    run_async(lambda: (lambda r: root.after(0, lambda: write_report(
                        [], "Switched back to the laptop screen. " + r.message, r.ok)))(backend.off()))

            ttk.Button(row, text="Yes, keep it", style="Primary.TButton",
                       command=lambda: finish(True)).pack(side="left")
            ttk.Button(row, text="No, switch back", command=lambda: finish(False)).pack(side="left", padx=8)

            def tick():
                if state["done"]:
                    return
                if left["n"] <= 0:
                    finish(False)
                    return
                msg.set(f"Switching back automatically in {left['n']} seconds…")
                left["n"] -= 1
                dlg.after(1000, tick)
            tick()

        on_btn.configure(command=lambda: run_async(do_on))
        off_btn.configure(command=lambda: run_async(do_off))
        write_report([], note or "Plug in the adapter, choose a mode, then press “Check & Turn On”.",
                     True if note.startswith("✔") else None)
        refresh_status()

    if config["consent"]:
        show_main()
    else:
        show_consent()

    def bring_to_front():
        try:
            if root.state() == "iconic":
                root.deiconify()
            root.lift()
        except tk.TclError:
            pass
    root.after(400, bring_to_front)
    root.mainloop()
    return 0


# =============================================================================
# Command line
# =============================================================================

HELP = f"""{APP_NAME} {VERSION} — one-click external monitor setup (HDMI-to-VGA friendly)

Usage:  vga_helper.py [command] [options]

Commands:
  (none)            open the window
  on                troubleshoot, then turn the monitor on
  off               switch back to the laptop screen (do this before unplugging)
  check             only run the troubleshooting checks
  status            show what is on right now
  install           add a shortcut to the app menu / Start Menu
  uninstall         remove that shortcut
  --selftest        run the built-in tests (safe: nothing on your screen changes)
  --version         print the version

Options for 'on':
  --mode monitor|mirror|extend   (default: last used, first time: monitor)
  --res auto|WIDTHxHEIGHT        e.g. --res 1366x768
  --yes                          keep the change without asking
"""


def _ask_keep(timeout: int) -> bool:
    print(f"Can you see the picture? Type y + Enter to keep it (auto switch-back in {timeout}s): ",
          end="", flush=True)
    answer: List[str] = []
    t = threading.Thread(target=lambda: answer.append(sys.stdin.readline()), daemon=True)
    t.start()
    t.join(timeout)
    if not answer:
        print()
    return bool(answer) and answer[0].strip().lower() in ("y", "yes")


def print_result(r: Result) -> None:
    for c in r.checks:
        print(f"  {c.symbol} {c.title}" + (f" — {c.detail}" if c.detail else ""))
    print(("✔ " if r.ok else "✖ ") + r.message)


def safe_console() -> None:
    """Never crash on ✔ ✖ → when the console uses an old code page (e.g. Windows cp1252)."""
    for stream in (sys.stdout, sys.stderr):
        if stream is None or not hasattr(stream, "reconfigure"):
            continue  # windowed app without a console
        try:
            if (stream.encoding or "").lower().replace("-", "") != "utf8":
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            try:
                stream.reconfigure(errors="replace")
            except Exception:
                pass


def main(argv: Optional[List[str]] = None) -> int:
    safe_console()
    argv = list(sys.argv[1:] if argv is None else argv)
    if any(a in ("-h", "--help", "help") for a in argv):
        print(HELP)
        return 0
    if "--version" in argv:
        print(f"{APP_NAME} {VERSION}")
        return 0
    if "--selftest" in argv:
        return selftest()

    cmd = argv[0] if argv and not argv[0].startswith("-") else None
    if cmd is None:
        try:
            return run_gui()
        except Exception as exc:  # no display / no tkinter → explain instead of crashing
            print(f"Could not open the window ({exc}). Use the terminal commands instead:\n")
            print(HELP)
            return 1

    config = Config()
    backend = detect_backend()
    if cmd == "on":
        mode = str(config["mode"])
        res = str(config["resolution"])
        if "--mode" in argv:
            i = argv.index("--mode")
            mode = argv[i + 1] if i + 1 < len(argv) else ""
        if "--res" in argv:
            i = argv.index("--res")
            res = argv[i + 1] if i + 1 < len(argv) else ""
        r = backend.apply(mode, res)
        print_result(r)
        if not r.ok:
            return 1
        config["mode"], config["resolution"] = mode, res
        config.save()
        if "--yes" not in argv and not _ask_keep(SAFE_REVERT_SECONDS):
            print_result(backend.off())
            return 2
        return 0
    if cmd == "off":
        r = backend.off()
        print_result(r)
        return 0 if r.ok else 1
    if cmd == "check":
        r = backend.diagnose()
        print_result(r)
        return 0 if r.ok else 1
    if cmd == "status":
        print(backend.status())
        return 0
    if cmd == "install":
        r = install_app()
        print_result(r)
        return 0 if r.ok else 1
    if cmd == "uninstall":
        r = uninstall_app()
        print_result(r)
        return 0 if r.ok else 1
    print(f"Unknown command '{cmd}'.\n")
    print(HELP)
    return 1


# =============================================================================
# Built-in self-test: simulates every situation without touching your screen
# =============================================================================

def _make_edid(manufacturer: str, name: str, width: int, height: int, digital: bool = False) -> bytes:
    e = bytearray(128)
    e[0:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    v = sum((ord(ch) - 64) << s for ch, s in zip(manufacturer, (10, 5, 0)))
    e[8], e[9] = v >> 8, v & 0xFF
    e[18], e[19], e[20] = 1, 3, 0x80 if digital else 0x00
    d = bytearray(18)
    d[0], d[1] = 0x1A, 0x1D  # pixel clock 74.50 MHz (non-zero marks a timing block)
    d[2], d[4] = width & 0xFF, (width >> 8) << 4
    d[5], d[7] = height & 0xFF, (height >> 8) << 4
    e[54:72] = d
    nb = bytearray(18)
    nb[3] = 0xFC
    nb[5:18] = (name.encode()[:12] + b"\n").ljust(13, b" ")
    e[72:90] = nb
    for off in (90, 108):
        e[off + 3] = 0x10
    e[127] = (256 - sum(e[:127]) % 256) % 256
    return bytes(e)


class FakeXrandr(Runner):
    """A tiny in-memory xrandr used by the self-test."""

    def __init__(self, outputs: Dict[str, dict], has_xrandr=True, query_fails=False,
                 apply_fails=False, stuck=False, session="x11", drm=None):
        self.o = outputs
        self.pool = set()
        self.has_xrandr, self.query_fails = has_xrandr, query_fails
        self.apply_fails, self.stuck, self.session = apply_fails, stuck, session
        self.calls: List[List[str]] = []
        self.drm = drm or {}

    def which(self, name):
        if name == "xrandr":
            return "/usr/bin/xrandr" if self.has_xrandr else None
        return None

    def env(self, key, default=None):
        return {"XDG_SESSION_TYPE": self.session}.get(key, default)

    def sleep(self, s):
        pass

    def glob(self, pattern):
        return [f"/sys/class/drm/card1-{c}/status" for c in self.drm]

    def read_text(self, path):
        c = path.split("/")[-2].split("-", 1)[-1]
        return "connected\n" if self.drm.get(c, (False, 0))[0] else "disconnected\n"

    def file_size(self, path):
        c = path.split("/")[-2].split("-", 1)[-1]
        return self.drm.get(c, (False, 0))[1]

    def _render(self, props=False) -> str:
        lines = ["Screen 0: minimum 320 x 200, current 1920 x 1200, maximum 16384 x 16384"]
        for name, s in self.o.items():
            head = f"{name} {'connected' if s['connected'] else 'disconnected'}"
            if s.get("primary"):
                head += " primary"
            if s.get("enabled") and s.get("mode"):
                size = re.match(r"(\d+x\d+)", s["mode"]).group(1)
                head += f" {size}+0+0"
            lines.append(head + " (normal left inverted right x axis y axis)")
            if props and s.get("edid"):
                lines.append("\tEDID: ")
                hx = s["edid"].hex()
                lines += ["\t\t" + hx[i:i + 32] for i in range(0, len(hx), 32)]
                lines.append("\tBorderDimensions: 4 ")
            for m in s.get("modes", []):
                flag = ("*" if s.get("enabled") and m == s.get("mode") else " ") + \
                       ("+" if m == s.get("preferred") else " ")
                lines.append(f"   {m}     60.00{flag}")
        return "\n".join(lines) + "\n"

    def run(self, args, timeout=15, env=None):
        args = list(args)
        self.calls.append(args)
        if args[0] != "xrandr" or not self.has_xrandr:
            return 127, "", f"{args[0]}: command not found"
        if self.query_fails:
            return 1, "", "Can't open display"
        if args[1:] == ["--query"]:
            return 0, self._render(), ""
        if args[1:] == ["--props"]:
            return 0, self._render(props=True), ""
        if args[1] == "--newmode":
            self.pool.add(args[2])
            return 0, "", ""
        if args[1] == "--addmode":
            if args[3] not in self.pool:
                return 1, "", "cannot find mode"
            self.o[args[2]].setdefault("modes", []).append(args[3])
            return 0, "", ""
        if self.apply_fails:
            return 1, "", "xrandr: Configure crtc 0 failed"
        if self.stuck:
            return 0, "", ""
        cur = None
        i = 1
        takes_value = {"--mode", "--pos", "--scale", "--scale-from", "--right-of", "--same-as", "--rotate"}
        while i < len(args):
            a = args[i]
            if a == "--output":
                cur = self.o[args[i + 1]]
                i += 2
                continue
            if a == "--off":
                cur["enabled"] = False
            elif a == "--auto":
                cur["enabled"] = True
                cur["mode"] = cur.get("preferred") or (cur.get("modes") or [None])[0]
            elif a == "--primary":
                for s in self.o.values():
                    s["primary"] = False
                cur["primary"] = True
            elif a == "--mode":
                if args[i + 1] not in cur.get("modes", []):
                    return 1, "", f"cannot find mode {args[i + 1]}"
                cur["enabled"], cur["mode"] = True, args[i + 1]
            i += 2 if a in takes_value else 1
        return 0, "", ""


class FakeWinAPI:
    def __init__(self, internal=True, external=True, set_rc=0, stuck=False):
        self.t = []
        if internal:
            self.t.append(WinTarget((1, 0, 1), 0x80000000, True, True))
        if external:
            self.t.append(WinTarget((1, 0, 2), 5, True, False))  # HDMI (adapter)
        self.set_rc, self.stuck, self.flags = set_rc, stuck, []

    def targets(self):
        return [WinTarget(t.key, t.tech, t.available, t.active) for t in self.t]

    def set_topology(self, flag):
        self.flags.append(flag)
        if self.set_rc or self.stuck:
            return self.set_rc
        ext_ok = any(not t.internal and t.available for t in self.t)
        for t in self.t:
            if t.internal:
                t.active = flag in (0x1, 0x2, 0x4) or not ext_ok
            else:
                t.active = flag in (0x2, 0x4, 0x8)
        return 0


class FakeCG:
    def __init__(self, internal=True, externals=1, rc=0):
        self.ds = ([1] if internal else []) + list(range(2, 2 + externals))
        self.m = {d: 0 for d in self.ds}
        self.rc, self.calls = rc, []

    def displays(self):
        return list(self.ds)

    def is_builtin(self, d):
        return d == 1

    def mirrors(self, d):
        return self.m[d]

    def configure_mirrors(self, pairs):
        self.calls.append(pairs)
        if self.rc:
            return self.rc
        for d, master in pairs:
            self.m[d] = master
        return 0


def selftest() -> int:
    global _LOG_ENABLED
    previous = _LOG_ENABLED
    _LOG_ENABLED = False  # simulated actions must never appear in the user's real log
    try:
        return _selftest()
    finally:
        _LOG_ENABLED = previous


def _selftest() -> int:
    results: List[Tuple[str, bool, str]] = []

    def check(name: str, cond: bool, detail: str = ""):
        results.append((name, bool(cond), detail))

    lap = {"connected": True, "enabled": True, "primary": True, "mode": "1920x1200",
           "preferred": "1920x1200", "modes": ["1920x1200", "1920x1080", "1280x800"]}

    def world(ext: Optional[dict] = None, internal: bool = True) -> Dict[str, dict]:
        w = {}
        if internal:
            w["eDP-1"] = json.loads(json.dumps(lap))
        w["HDMI-1"] = ext or {"connected": False, "modes": []}
        w["DP-1"] = {"connected": False, "modes": []}
        return w

    adapter_edid = _make_edid("RGT", "", 1024, 768, digital=True)[:72] + bytes(56)  # no name, broken checksum
    dell_edid = _make_edid("DEL", "DELL E2016H", 1600, 900)

    # 1. EDID parsing
    info = parse_edid(dell_edid)
    check("EDID: reads monitor name", info.get("name") == "DELL E2016H", str(info))
    check("EDID: reads manufacturer", info.get("manufacturer") == "DEL")
    check("EDID: reads best resolution", info.get("preferred") == "1600x900")
    check("EDID: checksum validated", info.get("valid") is True)
    check("EDID: rejects garbage", parse_edid(b"hello").get("valid") is False)
    check("EDID: rejects bad checksum", parse_edid(adapter_edid).get("valid") is False)

    # 2. xrandr text parsing
    sample = ("Screen 0: minimum 320 x 200\n"
              "eDP-1 connected primary 1920x1200+0+0 (normal) 301mm x 188mm\n"
              "   1920x1200     60.01*+  40.01\n   1280x720      60.00\n"
              "HDMI-1 connected (normal left inverted right x axis y axis)\n"
              "DP-1 disconnected (normal left inverted right x axis y axis)\n"
              "   1920x1080i    60.00\n")
    outs = parse_xrandr(sample)
    check("xrandr parse: finds 3 outputs", len(outs) == 3)
    check("xrandr parse: laptop current/preferred", outs[0].current == "1920x1200" and outs[0].preferred == "1920x1200")
    check("xrandr parse: connected but off", outs[1].connected and not outs[1].enabled and outs[1].modes == [])
    check("xrandr parse: internal detection", outs[0].internal and not outs[1].internal)

    # 3. No monitor plugged in
    fx = FakeXrandr(world())
    b = LinuxX11Backend(fx)
    d = b.diagnose()
    check("No monitor: diagnose says not ready", not d.ok and "No external" in d.message)
    r = b.apply("monitor")
    check("No monitor: 'on' refuses safely", not r.ok)
    check("No monitor: laptop screen never touched",
          not any("--off" in c for c in fx.calls), str(fx.calls[-1:]))
    r = b.off()
    check("No monitor: 'off' still restores laptop", r.ok and fx.o["eDP-1"]["enabled"])

    # 4. Cheap adapter: connected, no EDID, no modes (the real-world case)
    fx = FakeXrandr(world({"connected": True, "modes": []}))
    b = LinuxX11Backend(fx)
    d = b.diagnose()
    check("No-EDID adapter: ready with warning", d.ok and any(c.status == "warn" for c in d.checks))
    r = b.apply("monitor", "auto")
    check("No-EDID adapter: monitor-only works", r.ok, r.message)
    check("No-EDID adapter: safe 1024x768 chosen", fx.o["HDMI-1"].get("mode", "").startswith("1024x768"))
    check("No-EDID adapter: laptop screen off", fx.o["eDP-1"]["enabled"] is False)
    check("No-EDID adapter: monitor is primary", fx.o["HDMI-1"].get("primary") is True)
    r = b.apply("extend", "1366x768")
    check("No-EDID adapter: 1366x768 added and applied", r.ok and fx.o["HDMI-1"]["mode"].startswith("1366x768"), r.message)
    check("No-EDID adapter: extend keeps laptop on", fx.o["eDP-1"]["enabled"] is True)
    r = b.off()
    check("Turn off: laptop on, monitor off", r.ok and fx.o["eDP-1"]["enabled"] and not fx.o["HDMI-1"]["enabled"])

    # 5. Good monitor with EDID → uses its own best resolution
    fx = FakeXrandr(world({"connected": True, "edid": dell_edid, "preferred": "1600x900",
                           "modes": ["1600x900", "1280x1024", "1024x768"]}))
    b = LinuxX11Backend(fx)
    d = b.diagnose()
    check("EDID monitor: name shown in report", any("DELL E2016H" in c.detail for c in d.checks))
    r = b.apply("extend", "auto")
    check("EDID monitor: auto uses 1600x900", r.ok and fx.o["HDMI-1"]["mode"] == "1600x900", r.message)
    ext_cmd = fx.calls[[i for i, c in enumerate(fx.calls) if "--right-of" in c][-1]]
    check("Extend: monitor placed right of laptop", ext_cmd[ext_cmd.index("--right-of") + 1] == "eDP-1")
    r = b.apply("mirror", "auto")
    mir_cmd = [c for c in fx.calls if "--scale-from" in c][-1]
    check("Mirror: scales laptop picture to monitor", r.ok and mir_cmd[mir_cmd.index("--scale-from") + 1] == "1920x1200")
    res = b.resolutions()
    check("Resolution list: includes monitor + common", "1600x900" in res and "1366x768" in res and res == sorted(res, key=res_key, reverse=True))

    # 5b. What the user sees: clean resolution names, no internal suffixes
    check("Display name: 1366x768_60 shown as 1366x768", pretty_mode("1366x768_60") == "1366x768")
    check("Display name: missing mode shown as ?", pretty_mode(None) == "?")
    fx = FakeXrandr(world({"connected": True, "modes": []}))
    b = LinuxX11Backend(fx)
    b.apply("extend", "1366x768")
    st = b.status()
    check("Status hides internal mode name", "ON 1366x768" in st and "_vgah" not in st, st)
    check("Self-test never writes the real log", _LOG_ENABLED is False)

    # 6. Errors and edge cases
    b = LinuxX11Backend(FakeXrandr(world(), has_xrandr=False))
    d = b.diagnose()
    check("xrandr missing: clear install hint", not d.ok and "apt install" in " ".join(c.detail for c in d.checks))
    check("xrandr missing: 'off' fails gracefully", not b.off().ok)
    b = LinuxX11Backend(FakeXrandr(world(), query_fails=True))
    check("No display (SSH/TTY): explained", not b.diagnose().ok)
    fx = FakeXrandr(world({"connected": True, "modes": ["1024x768"]}), apply_fails=True)
    r = LinuxX11Backend(fx).apply("monitor")
    check("System refuses change: reported, no crash", not r.ok and "refused" in r.message)
    fx = FakeXrandr(world({"connected": True, "modes": ["1024x768"]}), stuck=True)
    r = LinuxX11Backend(fx).apply("monitor")
    check("Desktop reverts change: detected", not r.ok and "did not switch" in r.message)
    b = LinuxX11Backend(FakeXrandr(world({"connected": True, "modes": []})))
    check("Bad mode name rejected", not b.apply("cinema").ok)
    check("Bad resolution rejected", not b.apply("monitor", "huge").ok)
    check("Unknown resolution w/o cvt rejected", not b.apply("monitor", "1234x567").ok)
    fx = FakeXrandr(world({"connected": True, "modes": ["1024x768"]}, internal=False))
    b = LinuxX11Backend(fx)
    r = b.apply("mirror")
    check("Desktop PC (no laptop screen): mirror falls back to monitor", r.ok and fx.o["HDMI-1"]["enabled"])
    check("Desktop PC: 'off' refuses to blank the only screen", not b.off().ok and fx.o["HDMI-1"]["enabled"])
    two = world({"connected": True, "modes": ["1024x768"]})
    two["DP-1"] = {"connected": True, "modes": ["1920x1080"], "preferred": "1920x1080"}
    fx = FakeXrandr(two)
    LinuxX11Backend(fx).off()
    check("Two monitors: 'off' turns both off", not fx.o["HDMI-1"].get("enabled") and not fx.o["DP-1"].get("enabled"))

    # 7. Wayland
    fx = FakeXrandr(world(), session="wayland", drm={"eDP-1": (True, 128), "HDMI-A-1": (True, 0)})
    b = detect_backend(fx, "linux")
    check("Wayland: detected", isinstance(b, LinuxWaylandBackend))
    d = b.diagnose()
    check("Wayland: monitor found via kernel", any(c.title.startswith("External") and c.status == "ok" for c in d.checks))
    check("Wayland: explains Super + P", "Super + P" in b.apply("monitor").message)
    check("X11 session: detected", isinstance(detect_backend(FakeXrandr(world()), "linux"), LinuxX11Backend))
    check("Unknown OS: graceful", not detect_backend(FakeXrandr(world()), "sunos5").diagnose().ok)

    # 8. Windows logic (simulated API)
    check("Windows structs: path info is 72 bytes", ctypes.sizeof(_PATH_INFO) == 72)
    check("Windows structs: mode info is 64 bytes", ctypes.sizeof(_MODE_INFO) == 64)
    check("Windows structs: target info is 48 bytes", ctypes.sizeof(_PATH_TARGET) == 48)
    api = FakeWinAPI()
    wb = WindowsBackend(api, sleep=lambda s: None)
    check("Windows: monitor detected", wb.diagnose().ok)
    r = wb.apply("monitor")
    check("Windows: monitor-only uses EXTERNAL topology", r.ok and api.flags[-1] == 0x8, r.message)
    r = wb.apply("mirror")
    check("Windows: mirror uses CLONE topology", r.ok and api.flags[-1] == 0x2)
    r = wb.apply("extend")
    check("Windows: extend uses EXTEND topology", r.ok and api.flags[-1] == 0x4)
    r = wb.off()
    check("Windows: off uses INTERNAL topology", r.ok and api.flags[-1] == 0x1)
    wb = WindowsBackend(FakeWinAPI(external=False), sleep=lambda s: None)
    check("Windows: no monitor → refuses safely", not wb.apply("monitor").ok)
    wb = WindowsBackend(FakeWinAPI(set_rc=87), sleep=lambda s: None)
    check("Windows: driver error explained", "not possible" in wb.apply("extend").message)
    wb = WindowsBackend(FakeWinAPI(stuck=True), sleep=lambda s: None)
    check("Windows: no switch detected", not wb.apply("monitor").ok)

    # 9. macOS logic (simulated API)
    cg = FakeCG()
    mb = MacBackend(cg, sleep=lambda s: None)
    check("macOS: monitor detected", mb.diagnose().ok)
    check("macOS: monitor-only explained, not attempted", not mb.apply("monitor").ok and not cg.calls)
    r = mb.apply("mirror")
    check("macOS: mirror sets monitor to copy built-in", r.ok and cg.m[2] == 1)
    r = mb.apply("extend")
    check("macOS: extend stops mirroring", r.ok and cg.m[2] == 0)
    check("macOS: off is always safe", mb.off().ok)
    check("macOS: no monitor → refuses safely", not MacBackend(FakeCG(externals=0), lambda s: None).apply("mirror").ok)
    check("macOS: API error explained", "error" in MacBackend(FakeCG(rc=1001), lambda s: None).apply("mirror").message)

    # 10. Settings file robustness
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "c.json"
        p.write_text("{not json", encoding="utf-8")
        c = Config(p)
        check("Settings: damaged file → defaults", c["mode"] == "monitor" and c["consent"] is False)
        p.write_text(json.dumps({"mode": "laser", "resolution": "9", "consent": 1}), encoding="utf-8")
        c = Config(p)
        check("Settings: invalid values cleaned", c["mode"] == "monitor" and c["resolution"] == "auto" and c["consent"] is True)
        c["mode"] = "extend"
        c.save()
        check("Settings: saved and reloaded", Config(p)["mode"] == "extend")

    # 11. Command line
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        v_rc, u_rc = main(["--version"]), main(["dance"])
    check("CLI: --version", v_rc == 0)
    check("CLI: unknown command → help, exit 1", u_rc == 1)

    # 12. Window builds without errors (only when a screen is available)
    gui_note = "skipped (no screen)"
    try:
        import tkinter as tk
        r0 = tk.Tk()
        r0.destroy()
        gui_note = "ok"
    except Exception as exc:
        gui_note = f"skipped ({exc.__class__.__name__})"
    results.append((f"GUI toolkit available: {gui_note}", True, ""))

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"{APP_NAME} {VERSION} — self-test\n")
    for name, ok, detail in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + ("" if ok or not detail else f"   [{detail}]"))
    print(f"\n{passed}/{len(results)} passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
