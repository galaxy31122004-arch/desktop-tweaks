"""Glass media bar - iOS-style translucent, rounded, always-on-top media controller for Windows.

Usage:  pythonw glass-media-bar.py
  - drag anywhere on the background to move
  - click the progress bar to seek, drag the bottom slider for system volume
  - fades in on hover, semi-transparent otherwise
"""
import asyncio
import ctypes
import json
import math
import os
import subprocess
import sys
import threading
import time
import traceback
import tkinter as tk
from datetime import datetime, timedelta, timezone
from ctypes import wintypes

from PIL import Image, ImageDraw, ImageFont, ImageTk
from winsdk.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as SessionManager,
)

# ---------------------------------------------------------------- single instance
_mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\GlassMediaBar")
if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
    sys.exit(0)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass
try:
    UI = ctypes.windll.user32.GetDpiForSystem() / 96.0
except Exception:
    UI = 1.0

# ---------------------------------------------------------------- look
W, H = 300, 184                  # logical size
SS = 3                           # supersampling
RADIUS = 28
KEY = (1, 2, 3)                  # colour-key for the transparent corners
KEY_HEX = "#010203"
HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS_PATH = os.path.join(HERE, "settings.json")
LOG_PATH = os.path.join(HERE, "glass-media-bar.log")
DEFAULTS = {
    "opacity_hover": 0.88,     # mouse over the bar
    "opacity_idle": 0.85,      # normal, not hovered
    "opacity_dim": 0.60,      # after being unused for `dim_after_seconds`
    "dim_after_seconds": 6,    # set 0 to disable the extra fade
    "collapse_after_seconds": 10,      # shrink to song title only; 0 = never
    "eq_panel_hide_after_seconds": 15, # close the EQ panel when untouched (not if unsaved); 0 = never
    "tint_from_album_art": False,      # True = glass takes the album-art colour
    "blur_refresh_seconds": 3,         # how often the blurred background is re-captured
    "blur_refresh_seconds_battery": 15,
    "frosted_glass_on_battery": False,  # False = plain translucent tint on battery (no screen capture)
    "anim_fps": 20,                    # "running" dots animation
    "anim_fps_battery": 4,
    "agent_done_hide_minutes": 30,     # hide finished Claude/Codex sessions after this
    "agent_running_stale_minutes": 180,  # hide "running" entries that never finished
    "glass_blur": 0,                   # 0 = clear live see-through glass (no capture); 3-12 = frosted
    "glass_opacity": 0.42,             # clear glass: how dark the tint behind the text is (0..1)
    "hide_from_screenshots": True,     # bar never appears in screenshots / screen recordings
    "claude_usage": True,             # Claude usage card (session / weekly %) above the bar
    "claude_usage_refresh_seconds": 120,
    "claude_usage_refresh_seconds_battery": 300,
    "lid_switch": True,                # Lid GPU Saver work-mode switch (top row, left of the EQ editor)
    "lid_saver_dir": r"..\lid-gpu-saver",   # relative to this folder
    "phone_wifi": True,                # button: join the Wi-Fi the USB-connected phone is on
    "phone_wifi_dir": r"D:\Tools\phone-wifi",
}
AGENT_DIR = os.path.join(HERE, "agent-status")


def load_settings():
    cfg = dict(DEFAULTS)
    try:
        if os.path.exists(SETTINGS_PATH):
            with open(SETTINGS_PATH, encoding="utf-8") as f:
                cfg.update(json.load(f))
        else:
            with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
                json.dump(DEFAULTS, f, indent=2)
    except Exception:
        pass
    return cfg


def log(msg):
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except Exception:
        pass


SETTINGS = load_settings()
VK = {"play": 0xB3, "next": 0xB0, "prev": 0xB1}

# 64-bit safe: HWND_TOPMOST (-1) must be passed as a pointer-sized handle
_u32 = ctypes.windll.user32
_u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, wintypes.UINT]
_u32.SetWindowPos.restype = wintypes.BOOL
HWND_TOPMOST = wintypes.HWND(-1)


class _PowerStatus(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]


_saver_link = None


def saver_link():
    """The one LidSwitch object: this bar's connection to Lid GPU Saver (the main power flow)."""
    global _saver_link
    if _saver_link is None:
        d = os.path.normpath(os.path.join(HERE, SETTINGS.get("lid_saver_dir", r"..\lid-gpu-saver")))
        _saver_link = LidSwitch(d) if os.path.isdir(d) else False
    return _saver_link or None


def on_battery():
    """Power source as published by Lid GPU Saver; asks Windows only while the saver is not running."""
    link = saver_link()
    st = link.status() if link else None
    if st and st.get("power") in ("ac", "battery"):
        return st["power"] == "battery"
    ps = _PowerStatus()
    try:
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(ps)):
            return ps.ACLineStatus == 0
    except Exception:
        pass
    return False


def press_media_key(name):
    vk = VK[name]
    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
FONT_REG = r"C:\Windows\Fonts\segoeui.ttf"
FONT_SEMI = r"C:\Windows\Fonts\seguisb.ttf"
FONT_CJK = r"C:\Windows\Fonts\msyh.ttc"

WHITE = (255, 255, 255)
GREY = (232, 232, 240, 165)
TRACK = (255, 255, 255, 58)

_font_cache = {}


def font(path, size, text=""):
    if any(ord(c) > 0x2E7F for c in text):
        path = FONT_CJK
    key = (path, size)
    if key not in _font_cache:
        try:
            _font_cache[key] = ImageFont.truetype(path, size)
        except Exception:
            _font_cache[key] = ImageFont.load_default()
    return _font_cache[key]


# ---------------------------------------------------------------- volume (system master)
class Volume:
    """Master volume of the CURRENT default output device (follows headphone/speaker switches)."""
    def __init__(self):
        self.ep = None
        self.dev_id = None
        self.refresh()

    def refresh(self):
        """Re-bind if the default output device changed. Called about once a second."""
        try:
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            if getattr(self, "enum", None) is None:   # one enumerator, not a new one every second
                self.enum = AudioUtilities.GetDeviceEnumerator()
            dev = self.enum.GetDefaultAudioEndpoint(0, 1)  # eRender, eMultimedia
            dev_id = dev.GetId()
            if dev_id != self.dev_id or self.ep is None:
                iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                # QueryInterface, NOT ctypes.cast: a cast comtypes pointer has no AddRef of its
                # own but still Releases on __del__, so every re-bind (sleep/wake, DAC plug)
                # over-released the endpoint -> dangling COM pointer -> access violation in _ctypes
                self.ep = iface.QueryInterface(IAudioEndpointVolume)
                if self.dev_id is not None:
                    log("audio output device changed: volume re-bound")
                self.dev_id = dev_id
        except Exception:
            log("volume refresh error: " + traceback.format_exc())
            self.ep, self.dev_id, self.enum = None, None, None

    def get(self):
        self.refresh()
        try:
            return float(self.ep.GetMasterVolumeLevelScalar())
        except Exception:
            return 0.5

    def set(self, v):
        for attempt in (0, 1):
            try:
                self.ep.SetMasterVolumeLevelScalar(max(0.0, min(1.0, v)), None)
                return
            except Exception:
                if attempt:
                    log("volume set error: " + traceback.format_exc())
                self.dev_id = None
                self.refresh()


# ---------------------------------------------------------------- media session (background thread)
class Media:
    def __init__(self):
        self.state = dict(active=False, title="", artist="", pos=0.0, dur=0.0,
                          playing=False, stamp=time.time())
        self.tint = None
        self.own_loop = False      # repeat-one done by the bar (browsers ignore SMTC repeat)
        self.own_loop_at = 0.0
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        asyncio.set_event_loop(self.loop)
        self.loop.create_task(self._poll())
        self.loop.run_forever()

    async def _manager(self):
        # one shared manager for polling and commands (re-requesting it per click can hang)
        if getattr(self, "mgr", None) is None:
            self.mgr = await asyncio.wait_for(SessionManager.request_async(), timeout=4)
        return self.mgr

    @staticmethod
    def pick_session(mgr):
        """Current session, else a playing one, else any session."""
        s = mgr.get_current_session()
        if s:
            return s
        try:
            sessions = list(mgr.get_sessions())
        except Exception:
            return None
        for cand in sessions:
            try:
                if int(cand.get_playback_info().playback_status) == 4:
                    return cand
            except Exception:
                pass
        return sessions[0] if sessions else None

    @staticmethod
    async def _art_tint(props):
        """Dominant colour of the album art, toned down for a glass tint. None if no art."""
        try:
            if props.thumbnail is None:
                return None
            from io import BytesIO
            from PIL import ImageEnhance
            from winsdk.windows.storage.streams import Buffer, DataReader, InputStreamOptions
            stream = await props.thumbnail.open_read_async()
            size = int(stream.size)
            buf = Buffer(size)
            await stream.read_async(buf, size, InputStreamOptions.READ_AHEAD)
            reader = DataReader.from_buffer(buf)
            data = bytearray(buf.length)
            reader.read_bytes(data)
            art = Image.open(BytesIO(bytes(data))).convert("RGB")
            art = ImageEnhance.Color(art.resize((24, 24))).enhance(1.6)
            r, g, b = art.resize((1, 1), Image.BOX).getpixel((0, 0))
            # keep the hue, cap brightness so white text stays readable
            m = max(r, g, b, 1)
            f = min(1.0, 96 / m)
            return (int(r * f), int(g * f), int(b * f))
        except Exception:
            log("art tint error: " + traceback.format_exc().splitlines()[-1])
            return None

    async def _poll(self):
        misses = 0
        last_log = None
        while True:
            try:
                mgr = await self._manager()
                s = self.pick_session(mgr)
                misses = 0 if s else misses + 1
                if misses >= 5:          # stale manager? get a fresh one
                    self.mgr = None
                    misses = 0
                sig = (s.source_app_user_model_id if s else None)
                if sig != last_log:
                    log(f"session: {sig}")
                    last_log = sig
                if s:
                    props = await s.try_get_media_properties_async()
                    tl = s.get_timeline_properties()
                    info = s.get_playback_info()
                    playing = int(info.playback_status) == 4
                    try:  # 0 = off, 1 = repeat track, 2 = repeat list
                        repeat_ok = bool(info.controls.is_repeat_enabled)
                        repeat = int(info.auto_repeat_mode) if info.auto_repeat_mode is not None else 0
                    except Exception:
                        repeat_ok, repeat = False, 0
                    if not repeat_ok:  # our own repeat-one for players without repeat
                        repeat_ok, repeat = True, (1 if self.own_loop else 0)
                    start = tl.start_time.total_seconds()
                    pos = tl.position.total_seconds() - start
                    dur = tl.end_time.total_seconds() - start
                    if playing:  # position is a snapshot taken at last_updated_time
                        lu = tl.last_updated_time
                        if lu.tzinfo is None:
                            lu = lu.replace(tzinfo=timezone.utc)
                        pos += max(0.0, (datetime.now(timezone.utc) - lu).total_seconds())
                    track = (props.title, props.artist)
                    # browsers send the new title before the new timeline: until the timeline is
                    # updated after the track change, it still belongs to the previous song
                    now_utc = datetime.now(timezone.utc)
                    if track != getattr(self, "time_track", None):
                        first = getattr(self, "time_track", None) is None
                        self.time_track = track
                        # first song seen at start: its timeline is fine, not "stale"
                        self.track_changed = datetime(2000, 1, 1, tzinfo=timezone.utc) if first else now_utc
                    lu = tl.last_updated_time
                    if lu.tzinfo is None:
                        lu = lu.replace(tzinfo=timezone.utc)
                    if lu < self.track_changed - timedelta(seconds=0.5) and \
                            (now_utc - self.track_changed).total_seconds() < 30:
                        pos, dur = 0.0, 0.0   # stale: show --:-- for now
                    if dur > 0:
                        pos = min(pos, dur)
                    if (self.own_loop and playing and dur > 5 and pos >= dur - 1.6
                            and time.time() - self.own_loop_at > 4):
                        self.own_loop_at = time.time()
                        ok = await s.try_change_playback_position_async(0)
                        log(f"own loop: restart track -> {ok}")
                        pos = 0.0
                    if not SETTINGS["tint_from_album_art"]:
                        self.tint = None
                    elif track != getattr(self, "tint_track", None):
                        self.tint_track = track
                        self.tint = await self._art_tint(props)
                    self.state = dict(active=True, title=props.title or "Unknown",
                                      artist=props.artist or "", pos=pos, dur=dur,
                                      playing=playing, stamp=time.time(), tint=self.tint,
                                      repeat=repeat, repeat_ok=repeat_ok)
                else:
                    self.state = dict(active=False, title="", artist="", pos=0.0,
                                      dur=0.0, playing=False, stamp=time.time())
            except asyncio.TimeoutError:
                if last_log != "TIMEOUT":
                    log("Windows media session service did not answer (timeout)")
                    last_log = "TIMEOUT"
                self.mgr = None
                self.state = dict(active=False, title="", artist="", pos=0.0,
                                  dur=0.0, playing=False, stamp=time.time())
            except Exception:
                log("poll error: " + traceback.format_exc())
                self.mgr = None
            await asyncio.sleep(1)

    def cmd(self, name, arg=None):
        if getattr(self, "mgr", None) is None and name in VK:
            # media service not reachable right now: send the media key straight away
            press_media_key(name)
            log(f"cmd {name}: media-key (service unavailable)")
            return

        async def go():
            ok = False
            try:
                mgr = await self._manager()
                s = self.pick_session(mgr)
                if s:
                    if name == "play":
                        ok = await s.try_toggle_play_pause_async()
                    elif name == "next":
                        ok = await s.try_skip_next_async()
                    elif name == "prev":
                        ok = await s.try_skip_previous_async()
                    elif name == "seek":
                        ok = await s.try_change_playback_position_async(int(arg * 10_000_000))
                    elif name == "loop":
                        # cycle off -> list -> track -> off
                        pinfo = s.get_playback_info()
                        if not pinfo.controls.is_repeat_enabled:
                            # browsers answer True but ignore it: loop it ourselves (seek to 0 at the end)
                            self.own_loop = not self.own_loop
                            self.state = dict(self.state, repeat=1 if self.own_loop else 0, repeat_ok=True)
                            log(f"cmd loop: own repeat-one {'on' if self.own_loop else 'off'}")
                            return
                        cur = pinfo.auto_repeat_mode
                        cur = int(cur) if cur is not None else 0
                        nxt = {0: 2, 2: 1, 1: 0}.get(cur, 0)
                        from winsdk.windows.media import MediaPlaybackAutoRepeatMode
                        ok = await s.try_change_auto_repeat_mode_async(MediaPlaybackAutoRepeatMode(nxt))
                        if ok:
                            self.state = dict(self.state, repeat=nxt)
                log(f"cmd {name} -> {ok}")
            except Exception:
                log(f"cmd {name} error: " + traceback.format_exc())
            if not ok and name in VK:   # session refused: fall back to the media key
                press_media_key(name)
                log(f"cmd {name}: media-key fallback")
        asyncio.run_coroutine_threadsafe(go(), self.loop)


# ---------------------------------------------------------------- DAWN PRO 2 hardware EQ (background thread)
EQ_DIR = os.path.join(HERE, "eq-profiles")
EQ_STATE = os.path.join(HERE, "eq-state.json")


class HardwareEQ:
    """Cycles APO/AutoEQ .txt profiles into the Moondrop DAWN PRO 2 PEQ (RAM only, never flash).
    Re-applies the chosen profile when the DAC is plugged back in."""

    def __init__(self):
        self.profiles = []          # [(label, path)]
        self.idx = 0
        self.connected = False
        self.busy = False
        self.want = threading.Event()
        self.reload()
        try:
            with open(EQ_STATE, encoding="utf-8") as f:
                name = json.load(f).get("profile")
            for i, (_, p) in enumerate(self.profiles):
                if os.path.basename(p) == name:
                    self.idx = i
        except Exception:
            pass
        threading.Thread(target=self._run, daemon=True).start()

    @staticmethod
    def _label(path):
        try:
            with open(path, encoding="utf-8-sig") as f:
                for line in f:
                    if line.lower().startswith("# name:"):
                        return line.split(":", 1)[1].strip()
        except OSError:
            pass
        base = os.path.splitext(os.path.basename(path))[0]
        return base.lstrip("0123456789-_ ").replace("-", " ") or base

    def reload(self):
        try:
            files = sorted(f for f in os.listdir(EQ_DIR) if f.lower().endswith(".txt"))
        except OSError:
            files = []
        self.profiles = [(self._label(os.path.join(EQ_DIR, f)), os.path.join(EQ_DIR, f)) for f in files]
        self.idx = min(self.idx, max(0, len(self.profiles) - 1))
        self.locked = set()
        for _, p in self.profiles:
            try:
                with open(p, encoding="utf-8-sig") as f:
                    if any(line.strip().lower() == "# locked" for line in f):
                        self.locked.add(p)
            except OSError:
                pass

    def label(self):
        return self.profiles[self.idx][0] if self.profiles else "EQ"

    def next(self):
        """Click: go to the next profile and load it."""
        self.reload()
        if not self.profiles or not self.connected:
            return
        self.idx = (self.idx + 1) % len(self.profiles)
        try:
            with open(EQ_STATE, "w", encoding="utf-8") as f:
                json.dump({"profile": os.path.basename(self.profiles[self.idx][1])}, f)
        except OSError:
            pass
        self.want.set()

    def preview(self, bands, preamp):
        """Live edit from the editor: load these values (latest wins)."""
        self.pending = ([dict(b) for b in bands], float(preamp))
        self.want.set()

    def revert(self):
        """Editor closed without saving: put the chosen profile back."""
        self.pending = None
        self.reload()
        self.want.set()

    def select(self, path):
        self.reload()
        for i, (_, p) in enumerate(self.profiles):
            if os.path.normcase(p) == os.path.normcase(path):
                self.idx = i
                try:
                    with open(EQ_STATE, "w", encoding="utf-8") as f:
                        json.dump({"profile": os.path.basename(p)}, f)
                except OSError:
                    pass

    def _write(self, bands, preamp):
        import dawn_eq
        d = dawn_eq.Dawn()
        try:
            d.write_bands(bands)
            d.write_pregain(preamp)
        finally:
            d.close()

    def _apply(self):
        import dawn_eq
        self.busy = True
        try:
            pend, self.pending = getattr(self, "pending", None), None
            if pend:
                self._write(*pend)
                return
            label, path = self.profiles[self.idx]
            pre, bands = dawn_eq.parse_profile(path)
            self._write(bands, pre)
            log(f"EQ: loaded '{label}' into DAC (RAM)")
        except Exception:
            log("EQ load error: " + traceback.format_exc())
        finally:
            self.busy = False

    def _run(self):
        try:
            import dawn_eq
        except Exception:
            log("EQ: dawn_eq import failed: " + traceback.format_exc())
            return
        while True:
            try:
                now = bool(dawn_eq.hid_paths())
            except Exception:
                now = False
            if now and not self.connected:
                log("EQ: DAWN PRO 2 connected")
                self.connected = True
                if self.idx != 0:   # profile 0 is the one saved in the DAC flash already
                    self.want.set()
            elif not now and self.connected:
                log("EQ: DAWN PRO 2 disconnected")
                self.connected = False
            if self.want.is_set() and self.connected and self.profiles:
                self.want.clear()
                time.sleep(0.12 if getattr(self, "pending", None) else 0.5)  # debounce / settle
                if not self.want.is_set():   # newer request arrived: skip straight to it
                    self._apply()
                continue
            if self.want.is_set() and not self.connected:
                self.want.clear()   # nothing to send to: don't spin
            self.want.wait(3)


# ---------------------------------------------------------------- rendering
def fmt(t):
    t = max(0, int(t))
    return f"{t // 60}:{t % 60:02d}"


def fit(draw, text, fnt, maxw):
    if draw.textlength(text, font=fnt) <= maxw:
        return text
    while text and draw.textlength(text + "…", font=fnt) > maxw:
        text = text[:-1]
    return text + "…"


# layout (logical units)
PAD = 20
CLOSE_C, CLOSE_R = (W - 22, 24), 11
PROG_Y = 80
CTRL_Y = 130
PREV_X, PLAY_X, NEXT_X = W / 2 - 66, W / 2, W / 2 + 66
LOOP_X, LOOP_R = W - PAD - 10, 16
EQ_X = PAD + 10                    # "EQ" button, mirrors the loop button
VOL_Y = 166
VOL_X0, VOL_X1 = 44, W - PAD


def eq_pill_box(label):
    """Logical (x0, y0, x1, y1) of the EQ pill, left of the close button."""
    f = font(FONT_SEMI, 11, label)
    tw = ImageDraw.Draw(Image.new("L", (1, 1))).textlength(label, font=f)
    w = min(100, tw + 18)
    x1 = EQEDIT_C[0] - CLOSE_R - 5
    return (x1 - w, CLOSE_C[1] - 10, x1, CLOSE_C[1] + 10)


EQEDIT_C = (CLOSE_C[0] - CLOSE_R * 2 - 6, CLOSE_C[1])   # "open EQ editor" button, left of close


def lid_c(eq_shown):
    """Centre of the lid work-mode switch: left of the EQ editor button (or of close)."""
    return ((EQEDIT_C[0] if eq_shown else CLOSE_C[0]) - CLOSE_R * 2 - 6, CLOSE_C[1])


# ---------------------------------------------------------------- Lid GPU Saver work-mode switch
# Lid GPU Saver is the main flow: it alone writes the mode flags and publishes status.json. The bar
# reads that file, and a click only drops the wanted mode into mode.request for the saver to apply.
LID_MODES = ("auto", "work", "save")
LID_LABELS = {"auto": "Tự động", "work": "Làm việc", "save": "Tiết kiệm tối đa"}


class LidSwitch:
    def __init__(self, folder):
        self.dir = folder
        flag, off = "work-mode.flag", "work-mode.off"
        try:
            with open(os.path.join(folder, "config.json"), encoding="utf-8-sig") as f:
                wm = json.load(f).get("workMode", {})
            flag, off = wm.get("flagFile", flag), wm.get("forceOffFile", off)
        except Exception:
            pass
        self.flag = flag if os.path.isabs(flag) else os.path.join(folder, flag)
        self.off = off if os.path.isabs(off) else os.path.join(folder, off)
        self.status_path = os.path.join(folder, "status.json")
        self.request_path = os.path.join(folder, "mode.request")
        self._run = (0.0, False)
        self._st = None
        self._st_at = 0.0
        self._want = None         # (mode, until): clicked, the saver has not confirmed it yet

    def status(self):
        """Latest status.json while the saver runs (read at most once a second), else None."""
        if not self.running():
            self._st = None
            return None
        now = time.time()
        if now - self._st_at >= 1.0:
            self._st_at = now
            try:
                with open(self.status_path, encoding="utf-8-sig") as f:
                    self._st = json.load(f)
            except (OSError, ValueError):
                pass              # being replaced right now: keep the last good copy
        return self._st

    def mode(self):
        st = self.status()
        if st and st.get("mode") in LID_MODES:
            if self._want:
                if st["mode"] != self._want[0] and time.time() < self._want[1]:
                    return self._want[0]
                self._want = None
            return st["mode"]
        if os.path.exists(self.off):
            return "save"      # saver not running: show what it will find
        return "work" if os.path.exists(self.flag) else "auto"

    def running(self):
        """Is LidGpuSaver.exe running? Its single-instance mutex exists (access denied = exists,
        it runs elevated). Checked at most every 5 s."""
        t, v = self._run
        if time.time() - t > 5:
            k32 = ctypes.windll.kernel32
            k32.OpenMutexW.restype = ctypes.c_void_p
            h = k32.OpenMutexW(0x00100000, False, "Local\\LidGpuSaver_single_instance")  # SYNCHRONIZE
            v = bool(h) or k32.GetLastError() == 5
            if h:
                k32.CloseHandle(ctypes.c_void_p(h))
            self._run = (time.time(), v)
        return self._run[1]

    def cycle(self):
        """auto -> work -> save -> auto."""
        cur = self.mode()
        if not self.running():
            log("lid switch: Lid GPU Saver is not running, mode unchanged")
            return cur
        nxt = LID_MODES[(LID_MODES.index(cur) + 1) % 3]
        tmp = self.request_path + ".tmp"
        with open(tmp, "w", encoding="ascii") as f:
            f.write(nxt)
        os.replace(tmp, self.request_path)
        self._want = (nxt, time.time() + 5.0)
        log(f"lid work mode requested: {nxt}")
        return nxt


# ---------------------------------------------------------------- phone Wi-Fi button
# One click runs D:\Tools\phone-wifi once, in a thread: the laptop joins the network the
# USB-connected phone is on. Nothing runs until the click.
WIFI_RESULT = {0: "đã kết nối", 2: "chưa thấy điện thoại / ADB",
               3: "điện thoại chưa vào Wi-Fi", 4: "không thấy mã QR", 5: "không kết nối được",
               6: "laptop không có Wi-Fi"}


def wifi_c(eq_shown, lid_shown):
    """Centre of the phone Wi-Fi button: left of the lid switch (or in its place)."""
    x, y = lid_c(eq_shown)
    return (x - CLOSE_R * 2 - 6 if lid_shown else x, y)


class PhoneWifi:
    def __init__(self, folder):
        self.py = os.path.join(folder, ".venv", "Scripts", "python.exe")
        self.script = os.path.join(folder, "phone_wifi.py")
        self.busy = False
        self.text = ""
        self.until = 0.0

    def available(self):
        return os.path.exists(self.py) and os.path.exists(self.script)

    def view(self):
        """(busy, text to show now or None)"""
        return (self.busy, self.text if self.busy or time.time() < self.until else None)

    def start(self):
        if self.busy:
            return
        self.busy, self.text = True, "đang kiểm tra điện thoại..."
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        rc = 1
        try:
            p = subprocess.Popen([self.py, "-u", self.script, "--wait"], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                                 errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
            for line in p.stdout:
                if line.startswith("WAIT_QR"):
                    self.text = "mở mã QR trên điện thoại"
                elif line.startswith("RESULT "):   # not EOF: the adb daemon may hold the pipe
                    rc = int(line.split()[1])
                    break
        except Exception:
            log("phone wifi error: " + traceback.format_exc())
        log(f"phone wifi: result {rc}")    # never the network name
        self.text = WIFI_RESULT.get(rc, "lỗi")
        self.until = time.time() + 6
        self.busy = False


def render(st, vol, pressed, eq=None, lid=None, wifi=None):
    k = UI * SS
    w, h = int(W * k), int(H * k)

    def s(v):
        return v * k

    img, d = glass(w, h, s(RADIUS))

    # --- title / artist
    f_title = font(FONT_SEMI, int(s(16)), st["title"])
    f_art = font(FONT_REG, int(s(13)), st["artist"])
    maxw = s(W - PAD - 44)
    toast = None
    if lid is not None:  # (mode, saver running, show-name-now)
        mode, running, lid_toast = lid
        lx, ly = lid_c(eq is not None)
        d.ellipse([s(lx - CLOSE_R), s(ly - CLOSE_R), s(lx + CLOSE_R), s(ly + CLOSE_R)],
                  fill=(255, 255, 255, 34) if pressed != "lid" else (255, 255, 255, 90))
        # closed-laptop glyph, colour AND shape per mode (tool not running = same glyph, dimmer):
        #   auto = grey outline, work = white outline + "awake" dot, save = green filled lid
        rgb = {"auto": (232, 232, 240), "work": (255, 255, 255), "save": (120, 220, 150)}[mode]
        col = rgb + ((165 if mode == "auto" else 255) if running else (85 if mode == "auto" else 140),)
        lw4 = max(1, int(s(1.4)))
        lid_box = [s(lx - 5), s(ly - 4), s(lx + 5), s(ly + 1.5)]
        if mode == "save":
            d.rounded_rectangle(lid_box, radius=s(1.2), fill=col)
        else:
            d.rounded_rectangle(lid_box, radius=s(1.2), outline=col, width=lw4)
        d.line([s(lx - 7), s(ly + 4), s(lx + 7), s(ly + 4)], fill=col, width=lw4)
        if mode == "work":
            d.ellipse([s(lx - 1.4), s(ly - 2.7), s(lx + 1.4), s(ly + 0.1)], fill=col)
        maxw = s(lx - CLOSE_R - PAD - 6)
        if lid_toast:
            toast = "Gập máy: " + LID_LABELS[mode] + ("" if running else " · chưa chạy")
    if eq is not None:  # (label, DAC connected, loading, is-flat, show-name-now)
        label, connected, busy, flat, toast_on = eq
        if toast_on:
            toast = "EQ: " + label
        if lid is None:
            maxw = s(EQEDIT_C[0] - CLOSE_R - PAD - 6)
        # "EQ" text button left of "previous" (mirrors the loop button on the right)
        if pressed == "eq":
            txt = (180, 180, 188)
        elif not connected:
            txt = (255, 255, 255, 60)
        elif busy:
            txt = (255, 255, 255, 150)
        else:
            txt = GREY if flat else WHITE
        fe = font(FONT_SEMI, int(s(12.5)), "EQ")
        d.text((s(EQ_X), s(CTRL_Y)), "EQ", font=fe, fill=txt, anchor="mm")
        # editor button: circle with three slider lines
        ex, ey = EQEDIT_C
        d.ellipse([s(ex - CLOSE_R), s(ey - CLOSE_R), s(ex + CLOSE_R), s(ey + CLOSE_R)],
                  fill=(255, 255, 255, 34) if pressed != "eqedit" else (255, 255, 255, 90))
        lw3 = max(1, int(s(1.4)))
        for i, (ly, kx) in enumerate(((-3.5, -2), (0, 2.5), (3.5, -0.5))):
            d.line([s(ex - 5), s(ey + ly), s(ex + 5), s(ey + ly)], fill=(215, 215, 222), width=lw3)
            d.ellipse([s(ex + kx - 1.6), s(ey + ly - 1.6), s(ex + kx + 1.6), s(ey + ly + 1.6)],
                      fill=(240, 240, 246))
    if wifi is not None:  # (busy, text to show now)
        wx, wy = wifi_c(eq is not None, lid is not None)
        d.ellipse([s(wx - CLOSE_R), s(wy - CLOSE_R), s(wx + CLOSE_R), s(wy + CLOSE_R)],
                  fill=(255, 255, 255, 34) if pressed != "wifi" else (255, 255, 255, 90))
        wc = (120, 220, 150) if wifi[0] else (232, 232, 240)
        # dot and both arcs share one centre, equal gaps, whole glyph centred in the button.
        # Arcs are polygons from mirrored points: PIL's arc() rounds its box and looks lopsided.
        oy = wy + 3.2
        for r0, r1 in ((3.2, 4.6), (6.4, 7.8)):
            edge = [math.radians(a) for a in range(-45, 46, 3)]
            pts = ([(wx + r1 * math.sin(a), oy - r1 * math.cos(a)) for a in edge]
                   + [(wx + r0 * math.sin(a), oy - r0 * math.cos(a)) for a in reversed(edge)])
            d.polygon([(s(px), s(py)) for px, py in pts], fill=wc)
        d.ellipse([s(wx - 1.4), s(oy - 1.4), s(wx + 1.4), s(oy + 1.4)], fill=wc)
        maxw = s(wx - CLOSE_R - PAD - 6)
        if wifi[1]:
            toast = "Wi-Fi: " + wifi[1]
    if st["active"]:
        title, artist = st["title"], st["artist"]
    else:
        title, artist = "Chưa phát nhạc", "Mở nhạc để điều khiển"
    if toast:
        artist = toast
        f_art = font(FONT_REG, int(s(13)), artist)
    d.text((s(PAD), s(30)), fit(d, title, f_title, maxw), font=f_title, fill=WHITE, anchor="lm")
    # a Wi-Fi message may use the full width: the buttons end above this row
    artw = s(W - PAD * 2) if wifi is not None and wifi[1] else maxw
    d.text((s(PAD), s(52)), fit(d, artist, f_art, artw), font=f_art, fill=GREY, anchor="lm")

    # --- close button
    cx, cy = CLOSE_C
    d.ellipse([s(cx - CLOSE_R), s(cy - CLOSE_R), s(cx + CLOSE_R), s(cy + CLOSE_R)],
              fill=(255, 255, 255, 34) if pressed != "close" else (255, 90, 90, 120))
    o = 3.6
    lw = max(1, int(s(1.7)))
    d.line([s(cx - o), s(cy - o), s(cx + o), s(cy + o)], fill=(215, 215, 222), width=lw)
    d.line([s(cx - o), s(cy + o), s(cx + o), s(cy - o)], fill=(215, 215, 222), width=lw)

    # --- progress
    dur = st["dur"]
    pos = st["pos"]
    if st["playing"]:
        pos += time.time() - st["stamp"]
    if dur > 0:
        pos = min(pos, dur)
    frac = (pos / dur) if dur > 0 else 0.0
    x0, x1, ph = PAD, W - PAD, 5
    d.rounded_rectangle([s(x0), s(PROG_Y - ph / 2), s(x1), s(PROG_Y + ph / 2)], radius=s(ph / 2), fill=TRACK)
    if frac > 0:
        d.rounded_rectangle([s(x0), s(PROG_Y - ph / 2), s(x0 + (x1 - x0) * frac), s(PROG_Y + ph / 2)],
                            radius=s(ph / 2), fill=WHITE)
    f_small = font(FONT_REG, int(s(10.5)))
    d.text((s(x0), s(PROG_Y + 14)), fmt(pos), font=f_small, fill=GREY, anchor="lm")
    d.text((s(x1), s(PROG_Y + 14)), fmt(dur) if dur > 0 else "--:--", font=f_small, fill=GREY, anchor="rm")

    # --- transport controls
    def double_tri(cx, cy, direction, col):
        tw, th = 13, 15
        for off in (-tw / 2, tw / 2):
            c = cx + off
            if direction < 0:
                pts = [(c - tw / 2, cy), (c + tw / 2, cy - th / 2), (c + tw / 2, cy + th / 2)]
            else:
                pts = [(c + tw / 2, cy), (c - tw / 2, cy - th / 2), (c - tw / 2, cy + th / 2)]
            d.polygon([(s(px), s(py)) for px, py in pts], fill=col)

    double_tri(PREV_X, CTRL_Y, -1, WHITE if pressed != "prev" else (180, 180, 188))
    double_tri(NEXT_X, CTRL_Y, +1, WHITE if pressed != "next" else (180, 180, 188))

    r = 25
    d.ellipse([s(PLAY_X - r), s(CTRL_Y - r), s(PLAY_X + r), s(CTRL_Y + r)],
              fill=WHITE if pressed != "play" else (205, 205, 212))
    dark = (28, 28, 33)
    if st["playing"]:
        for bx in (-9, 3):
            d.rounded_rectangle([s(PLAY_X + bx), s(CTRL_Y - 9), s(PLAY_X + bx + 6), s(CTRL_Y + 9)],
                                radius=s(1.6), fill=dark)
    else:
        pts = [(PLAY_X - 6, CTRL_Y - 10), (PLAY_X - 6, CTRL_Y + 10), (PLAY_X + 11, CTRL_Y)]
        d.polygon([(s(px), s(py)) for px, py in pts], fill=dark)

    # --- loop (repeat) button: dim = off, white = on, "1" badge = repeat one track
    rep = st.get("repeat", 0) if st["active"] else 0
    if not (st["active"] and st.get("repeat_ok")):
        lc = (255, 255, 255, 50)       # app does not support repeat
    elif pressed == "loop":
        lc = (180, 180, 188)
    else:
        lc = WHITE if rep else GREY
    lx, ly = LOOP_X, CTRL_Y
    lw2 = max(1, int(s(1.7)))
    bw, bh = 8, 5.5
    d.rounded_rectangle([s(lx - bw), s(ly - bh), s(lx + bw), s(ly + bh)], radius=s(4), outline=lc, width=lw2)
    d.polygon([(s(lx + 1), s(ly - bh - 3.2)), (s(lx + 5), s(ly - bh)), (s(lx + 1), s(ly - bh + 3.2))], fill=lc)
    d.polygon([(s(lx - 1), s(ly + bh - 3.2)), (s(lx - 5), s(ly + bh)), (s(lx - 1), s(ly + bh + 3.2))], fill=lc)
    if rep == 1:
        d.text((s(lx), s(ly + 0.5)), "1", font=font(FONT_SEMI, int(s(8))), fill=lc, anchor="mm")

    # --- volume
    sx, sy = PAD, VOL_Y
    d.polygon([(s(sx), s(sy - 3)), (s(sx + 4), s(sy - 3)), (s(sx + 9), s(sy - 7)),
               (s(sx + 9), s(sy + 7)), (s(sx + 4), s(sy + 3)), (s(sx), s(sy + 3))], fill=GREY)
    if vol > 0.05:
        d.arc([s(sx + 7), s(sy - 6), s(sx + 17), s(sy + 6)], -55, 55, fill=GREY, width=max(1, int(s(1.5))))
    th = 4
    d.rounded_rectangle([s(VOL_X0), s(VOL_Y - th / 2), s(VOL_X1), s(VOL_Y + th / 2)], radius=s(th / 2), fill=TRACK)
    vx = VOL_X0 + (VOL_X1 - VOL_X0) * vol
    d.rounded_rectangle([s(VOL_X0), s(VOL_Y - th / 2), s(vx), s(VOL_Y + th / 2)], radius=s(th / 2), fill=WHITE)
    d.ellipse([s(vx - 6), s(VOL_Y - 6), s(vx + 6), s(VOL_Y + 6)], fill=WHITE)

    return img.resize((int(W * UI), int(H * UI)), Image.LANCZOS)


# ---------------------------------------------------------------- compact bar + agent list
COMPACT_H = 44
ROW = 26
AG_PADV = 8
GAP = 8
DONE_COL = (120, 220, 150)


def read_agents():
    """Claude/Codex sessions written by agent-status.py, oldest first."""
    out = []
    now = time.time()
    done_max = float(SETTINGS["agent_done_hide_minutes"]) * 60
    run_max = float(SETTINGS["agent_running_stale_minutes"]) * 60
    try:
        names = os.listdir(AGENT_DIR)
    except OSError:
        return out
    for fn in names:
        p = os.path.join(AGENT_DIR, fn)
        if fn.endswith(".info") and fn[:-5] + ".json" not in names:
            try:   # side file of a session that ended without SessionEnd: drop after a day
                if now - os.path.getmtime(p) > 86400:
                    os.remove(p)
            except OSError:
                pass
        if not fn.endswith(".json"):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                a = json.load(f)
        except Exception:
            continue
        age = now - float(a.get("ts", 0))
        if age > (done_max if a.get("state") in ("done", "ready") else run_max):
            continue
        a["path"] = p
        try:   # model / context / cost, written by ~/.claude/statusline.ps1 (Claude only)
            with open(p[:-5] + ".info", encoding="utf-8-sig") as f:
                a["info"] = json.load(f)
        except Exception:
            a["info"] = None
        out.append(a)
    out.sort(key=lambda a: a.get("ts", 0))
    return out[-6:]


CRAB_H = 66        # the single "crab" card above the bar (one card, however many sessions)


def agents_height(n):
    return CRAB_H if n else 0


_PRIO = {"needs": 3, "running": 2, "done": 1, "ready": 0}


def pick_agent(agents):
    """The one session the crab shows: needs you > working > done > ready, newest first."""
    return max(agents, key=lambda a: (_PRIO.get(a.get("state"), 0), a.get("ts", 0)))


_glass_cache = {}


def glass(w, h, radius):
    """Transparent RGBA layer with the glass sheen + hairline rim; the blurred backdrop
    itself is composited underneath by App.draw(). Cached per size."""
    key = (w, h, radius)
    if key not in _glass_cache:
        _glass_cache[key] = _glass(w, h, radius)
    img = _glass_cache[key].copy()
    return img, ImageDraw.Draw(img)


def _diag(w, h, f):
    """L gradient image: f(u, v) with u, v in 0..1 (computed on a small grid, then smoothed up)."""
    g = Image.new("L", (48, 48))
    gp = g.load()
    for j in range(48):
        for i in range(48):
            gp[i, j] = max(0, min(255, int(f(i / 47, j / 47))))
    return g.resize((w, h), Image.BICUBIC)


def _glass(w, h, radius):
    """Real-glass look: soft top sheen, specular rim that catches light at the top-left and
    (weaker) bottom-right, a thin inner glow and a faint shadow inside the bottom edge."""
    from PIL import ImageChops, ImageFilter
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    body = Image.new("L", (w, h), 0)
    ImageDraw.Draw(body).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    px = UI * SS   # one logical px in supersampled pixels
    # sheen: white fading out over the upper half
    sheen = _diag(w, h, lambda u, v: max(0.0, 1 - v / 0.55) ** 1.6 * 30)
    img.paste((255, 255, 255, 255), (0, 0), ImageChops.multiply(sheen, body))
    # faint shadow inside the bottom edge (gives the slab some thickness)
    shade = _diag(w, h, lambda u, v: max(0.0, (v - 0.82) / 0.18) ** 2 * 40)
    img.paste((0, 0, 10, 255), (0, 0), ImageChops.multiply(shade, body))
    # thin inner glow just inside the rim
    ring_in = Image.new("L", (w, h), 0)
    ins = int(2.2 * px)
    ImageDraw.Draw(ring_in).rounded_rectangle([ins, ins, w - 1 - ins, h - 1 - ins],
                                              radius=max(1, radius - ins), outline=255,
                                              width=max(1, int(1.6 * px)))
    ring_in = ring_in.filter(ImageFilter.GaussianBlur(1.6 * px))
    glow = ImageChops.multiply(ring_in, _diag(w, h, lambda u, v: 40 + 60 * max(0.0, 1 - (u + v))))
    img.paste((255, 255, 255, 255), (0, 0), glow)
    # specular rim: bright where light hits (top-left), a weaker kick at the bottom-right
    rim = Image.new("L", (w, h), 0)
    ImageDraw.Draw(rim).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, outline=255,
                                          width=max(1, int(1.3 * px)))
    light = _diag(w, h, lambda u, v: 46 + 190 * max(0.0, 1 - (u * 0.8 + v * 1.4)) ** 1.5
                  + 110 * max(0.0, (u * 0.8 + v * 1.4) - 1.45) ** 1.5)
    img.paste((255, 255, 255, 255), (0, 0), ImageChops.multiply(rim, light))
    return img


def refract(base, cards, w, h):
    """Lens bend at the rim of each glass card: the outer band of the card shows the backdrop
    squeezed in from a wider band, the middle is slightly magnified - like a thick glass slab."""
    out = base.copy()
    e = int(14 * UI)                 # rim band width (px)
    pull = int(9 * UI)               # how far the band reaches in (px)
    for y, ch, r in cards:
        y0, y1 = int(y * UI), int((y + ch) * UI)
        x0, x1 = 0, w
        if y1 - y0 < 2 * (e + pull) + 4 or x1 - x0 < 2 * (e + pull) + 4:
            continue
        # destination grid lines and where each one samples from
        dx = [x0, x0 + e, x1 - e, x1]
        sx = [x0, x0 + e + pull, x1 - e - pull, x1]
        dy = [y0, y0 + e, y1 - e, y1]
        sy = [y0, y0 + e + pull, y1 - e - pull, y1]
        mesh = []
        for j in range(3):
            for i in range(3):
                mesh.append(((dx[i], dy[j], dx[i + 1], dy[j + 1]),
                             (sx[i], sy[j], sx[i], sy[j + 1], sx[i + 1], sy[j + 1], sx[i + 1], sy[j])))
        warped = base.transform((w, h), Image.MESH, mesh, Image.BILINEAR)
        out.paste(warped.crop((x0, y0, x1, y1)), (x0, y0))
    return out


def card_mask(w, h, cards):
    """Anti-aliased L mask (window size, pixels) of the rounded cards: [(y, h, radius)] logical."""
    k = UI * SS
    m = Image.new("L", (int(w * SS), int(h * SS)), 0)
    dm = ImageDraw.Draw(m)
    for y, ch, r in cards:
        dm.rounded_rectangle([0, y * k, w * SS - 1, (y + ch) * k - 1], radius=r * k, fill=255)
    return m.resize((w, h), Image.LANCZOS)


DEFAULT_TINT = (40, 44, 60)   # slate blue-grey (the look the user picked)


def make_backdrop(shot, tint):
    """Blur + tint a screenshot of what is behind the window (acrylic look)."""
    from PIL import ImageFilter
    w, h = shot.size
    # glass_blur 0 = clear see-through glass (default); >0 = frosted
    radius = float(SETTINGS["glass_blur"])
    if radius > 0:
        small = shot.resize((max(1, w // 2), max(1, h // 2)), Image.BILINEAR)
        small = small.filter(ImageFilter.GaussianBlur(radius=radius * UI))
        blur = small.resize((w, h), Image.BILINEAR)
        tinted = Image.blend(blur, Image.new("RGB", (w, h), tint), 0.18)
    else:
        tinted = Image.blend(shot.convert("RGB"), Image.new("RGB", (w, h), tint), 0.08)
    glassy = tinted
    # readability: if what's behind is bright, darken just enough for white text
    from PIL import ImageStat
    lum = ImageStat.Stat(glassy.convert("L")).mean[0]
    target = 88.0
    if lum > target:
        glassy = Image.blend(Image.new("RGB", (w, h), (20, 23, 34)), glassy, target / lum)
    return glassy


def render_compact(st):
    k = UI * SS
    img, d = glass(int(W * k), int(COMPACT_H * k), int(COMPACT_H / 2 * k))
    title = st["title"] if st["active"] else "Chưa phát nhạc"
    f = font(FONT_SEMI, int(14 * k), title)
    x = PAD
    if st["active"]:  # small playing / paused glyph
        cy = COMPACT_H / 2
        if st["playing"]:
            for bx in (0, 5):
                d.rounded_rectangle([(x + bx) * k, (cy - 5) * k, (x + bx + 3) * k, (cy + 5) * k],
                                    radius=k, fill=GREY)
        else:
            d.polygon([(x * k, (cy - 5) * k), (x * k, (cy + 5) * k), ((x + 8) * k, cy * k)], fill=GREY)
        x += 18
    d.text((x * k, COMPACT_H / 2 * k), fit(d, title, f, (W - x - PAD) * k), font=f, fill=WHITE, anchor="lm")
    return img.resize((int(W * UI), int(COMPACT_H * UI)), Image.LANCZOS)


_agents_cache = (None, None)

# Clawd, the pixel mascot: ported from ClaudeBar (MIT), see clawd.py.
import clawd as _clawd
import clawd_art as _clawd_art
CLAWD_ART = os.path.join(HERE, "clawd-art", "clawd.ase")   # drawn in LibreSprite; tags = moods

CODEX_BODY = (122, 150, 235, 255)
CLAWD_P = 3.2            # logical size of one sprite pixel
CRAB_TEXT_X = PAD * 0.7 + 36 * CLAWD_P * _clawd_art.ART_SCALE + 8   # right of Clawd + his props
_clawds = {}
CRAB_TAP = {"mood": None, "until": 0.0}         # set by a tap (App), read by the renderer


NEEDS_COL = (245, 190, 95)
VERBS = ("Thinking", "Finagling", "Hustling", "Pondering", "Tinkering", "Brewing", "Noodling")


def _elapsed(sec):
    sec = int(max(0, sec))
    return f"{sec}s" if sec < 60 else (f"{sec // 60}m {sec % 60:02d}s" if sec < 3600
                                       else f"{sec // 3600}h {sec % 3600 // 60:02d}m")


def _crab_lines(a, t):
    """(title, title colour, subtitle) for the shown session at time t."""
    st = a.get("state")
    if st == "needs":
        msg = a.get("message") or "Claude is asking for permission"
        return "Needs you", NEEDS_COL, msg
    if st == "done":
        return "Done!", DONE_COL, "All finished"
    if st == "ready":
        return "Ready", WHITE, "Waiting for your prompt"
    started = float(a.get("started") or a.get("ts") or t)
    verb = VERBS[int((t - started) // 6 + started) % len(VERBS)]
    dots = "." * (int(t * 2) % 4)
    act = a.get("activity") or "Working"
    return verb + dots, WHITE, f"{act} · {_elapsed(t - started)}"


TYPING_ACTS = ("Editing files", "Writing files", "Editing notebook")
SEARCH_ACTS = ("Reading files", "Searching code", "Searching files", "Reading the web",
               "Searching the web")
COOKING_VERBS = ("Noodling", "Brewing")
WORK_FALLBACK = {"typing": "working", "searching": "working", "thinking": "working",
                 "cooking": "working"}
MEDIA_PLAYING = {"on": False}                    # set by App.tick from the media session


def crab_mood(a, t):
    """Clawd's mood for the shown session (a tap overrides it for a few seconds).
    While Claude works the scene follows the tool: typing on a laptop (edits), detective
    (reading / searching), thinking (prompt just sent), cooking (Noodling / Brewing), hammer."""
    if CRAB_TAP["mood"] and t < CRAB_TAP["until"]:
        return CRAB_TAP["mood"]
    st = a.get("state")
    inf = a.get("info") or {}
    if st == "needs":
        return "attention"
    if st == "running":
        act = a.get("activity") or ""
        if act in TYPING_ACTS:
            return "typing"
        if act in SEARCH_ACTS:
            return "searching"
        if _crab_lines(a, t)[0].rstrip(".") in COOKING_VERBS:
            return "cooking"
        return "working" if act else "thinking"
    if float(inf.get("ctx_pct") or 0) >= 80:
        return "worried"
    age = t - float(a.get("ts") or t)
    if st == "done":
        if age < 8:
            return "happy"
    if MEDIA_PLAYING["on"]:
        return "jam"                                 # headphones on while music plays
    return "sleepy" if age > 300 else "idle"


def _draw_crab(img, a, t):
    """Draw Clawd straight onto the final-scale card so his pixels stay crisp."""
    tool = a.get("tool") or "claude"
    c = _clawds.get(tool)
    if c is None:
        body = CODEX_BODY if tool == "codex" else _clawd.ORANGE
        c = _clawd.Clawd(body)
        if os.path.exists(CLAWD_ART):   # the LibreSprite file wins for every mood it has a tag for
            recolor = {_clawd.ORANGE[:3]: body[:3]} if tool == "codex" else None
            c = _clawd_art.SpriteClawd(CLAWD_ART, c, recolor)
            if c.error:
                log("clawd.ase: " + c.error)
        _clawds[tool] = c
    mood = crab_mood(a, t)
    if not (isinstance(c, _clawd_art.SpriteClawd) and c.has(mood)):
        mood = WORK_FALLBACK.get(mood, mood)        # the code-drawn Clawd only knows "working"
    c.set_mood(mood, t)
    p = max(2, round(CLAWD_P * UI))
    ox = int(PAD * 0.7 * UI)
    row_h = int(CRAB_H * UI)
    oy = (row_h - _clawd.ROWS * p) // 2 + p // 2
    # Clawd + props only, and never over the text whatever the rounding of his pixel size
    layer = Image.new("RGBA", (min(img.width, ox + 31 * p, int((CRAB_TEXT_X - 3) * UI)), row_h), (0, 0, 0, 0))
    c.draw(layer, ox, oy, p, t)
    img.alpha_composite(layer)


def render_agents(agents, t, info=False, usage=None):
    """One glass card with the crab for the most important session. The text layer is cached
    (it changes a few times a second); the crab is redrawn every frame. info=True (after a tap)
    shows model / context / session cost instead of the state text."""
    global _agents_cache
    a = pick_agent(agents)
    if info:
        inf = a.get("info") or {}
        key = ("info", a.get("tool"), json.dumps(inf, sort_keys=True), usage)
        if _agents_cache[0] != key:
            _agents_cache = (key, _render_crab_info(a, inf, usage))
    else:
        title, tcol, sub = _crab_lines(a, t)
        others = sum(1 for b in agents if b is not a and b.get("state") in ("running", "needs"))
        key = (a.get("tool"), a.get("name"), a.get("state"), title, sub, others, usage)
        if _agents_cache[0] != key:
            _agents_cache = (key, _render_crab_static(a, title, tcol, sub, others, usage))
    img = _agents_cache[1].copy()
    _draw_crab(img, a, t)
    return img


def _tok(n):
    n = float(n or 0)
    if n >= 1e6:
        return f"{n / 1e6:.1f}".rstrip("0").rstrip(".") + "M"
    return f"{n / 1e3:.0f}k" if n >= 1e3 else f"{n:.0f}"


def _crab_card(usage):
    """Glass card for Clawd; with usage (a ClaudeUsage view) the session / weekly rows go
    underneath in the same card. Returns (img, draw, k, total logical height)."""
    k = UI * SS
    if usage is None:
        img, d = glass(int(W * k), int(CRAB_H * k), int(CRAB_H / 2 * k))
        return img, d, k, CRAB_H
    h = CRAB_H + USAGE_BODY_H
    img, d = glass(int(W * k), int(h * k), int(18 * k))
    _draw_usage_body(d, k, usage, USAGE_MERGE_DY)
    return img, d, k, h


def crab_card_height(usage_on):
    return CRAB_H + (USAGE_BODY_H if usage_on else 0)


def _render_crab_info(a, inf, usage=None):
    img, d, k, full_h = _crab_card(usage)
    h = CRAB_H
    x = CRAB_TEXT_X
    right = W - PAD
    f_cap = font(FONT_SEMI, int(8.5 * k))
    f_val = font(FONT_SEMI, int(12.5 * k))
    f_small = font(FONT_REG, int(11 * k))
    if not inf:
        msg = "No model info for Codex" if a.get("tool") == "codex" else "Model info appears after the next reply"
        d.text((x * k, h / 2 * k), fit(d, msg, f_small, (right - x) * k), font=f_small, fill=GREY, anchor="lm")
        return img.resize((int(W * UI), int(full_h * UI)), Image.LANCZOS)
    span = right - x
    widths = (span * 0.37, span * 0.35, span * 0.28)     # model | context | session
    cap_y, val_y = h / 2 - 8, h / 2 + 8

    def cap(cx, text):
        d.text((cx * k, cap_y * k), text, font=f_cap, fill=GREY, anchor="lm")
        return d.textlength(text, font=f_cap) / k

    # model (+ effort)
    eff = str(inf.get("effort") or "").upper()
    mcap = "MODEL" + (f" · {eff}" if eff else "")
    d.text((x * k, cap_y * k), fit(d, mcap, f_cap, (widths[0] - 6) * k), font=f_cap, fill=GREY, anchor="lm")
    d.text((x * k, val_y * k), fit(d, str(inf.get("model") or "?"), f_val, (widths[0] - 5) * k),
           font=f_val, fill=WHITE, anchor="lm")
    # context: caption + small % bar beside it, used/size below
    cx = x + widths[0]
    pct = float(inf.get("ctx_pct") or 0)
    bx = cx + cap(cx, "CONTEXT") + 5
    bw = min(26, cx + widths[1] - 6 - bx)
    if bw > 8:
        d.rounded_rectangle([bx * k, (cap_y - 1.6) * k, (bx + bw) * k, (cap_y + 1.6) * k],
                            radius=1.6 * k, fill=TRACK)
        if pct > 0:
            d.rounded_rectangle([bx * k, (cap_y - 1.6) * k, (bx + max(3.2, bw * min(pct, 100) / 100)) * k,
                                 (cap_y + 1.6) * k], radius=1.6 * k, fill=_pct_col(pct))
    ctx = f"{_tok(inf.get('ctx_used'))}/{_tok(inf.get('ctx_size'))}"
    d.text((cx * k, val_y * k), fit(d, ctx, f_val, (widths[1] - 5) * k), font=f_val, fill=WHITE, anchor="lm")
    # session: cost, lines changed in the caption when it fits
    sx = cx + widths[1]
    lines = f"SESSION  +{inf.get('lines_add') or 0} −{inf.get('lines_del') or 0}"
    cap(sx, lines if d.textlength(lines, font=f_cap) / k <= right - sx else "SESSION")
    cost = inf.get("cost")
    val = f"${float(cost):.2f}" if cost is not None else "?"
    d.text((sx * k, val_y * k), fit(d, val, f_val, (right - sx) * k), font=f_val, fill=WHITE, anchor="lm")
    return img.resize((int(W * UI), int(full_h * UI)), Image.LANCZOS)


def _render_crab_static(a, title, tcol, sub, others, usage=None):
    img, d, k, full_h = _crab_card(usage)
    h = CRAB_H
    x = CRAB_TEXT_X
    f_title = font(FONT_SEMI, int(13.5 * k))
    f_sub = font(FONT_REG, int(11 * k), sub)
    f_tag = font(FONT_REG, int(10.5 * k))
    name = str(a.get("name", "?"))
    tag = ("Codex" if a.get("tool") == "codex" else "Claude") + " · " + name
    if others:
        tag = f"+{others}  " + tag
    right = W - PAD
    if a.get("state") in ("done", "ready"):     # small "x" to dismiss
        cy = h / 2
        lw = max(1, int(1.6 * k))
        for s in (1, -1):
            d.line([((right - 9) * k, (cy - 4.5 * s) * k), (right * k, (cy + 4.5 * s) * k)],
                   fill=GREY, width=lw)
        right -= 18
    tw = d.textlength(title, font=f_title) / k
    tw_fixed = d.textlength(title.rstrip("."), font=f_title) / k + 14   # no jitter from the dots
    d.text((x * k, (h / 2 - 7.5) * k), title, font=f_title, fill=tcol, anchor="lm")
    ft = font(FONT_REG, int(10.5 * k), tag) if any(ord(c) > 0x2E7F for c in tag) else f_tag
    tx = x + max(tw, tw_fixed) + 8
    inc = usage_incident(usage)
    if inc and right - tx > 40:     # Claude incident: replaces the project tag, with a dot
        txt = fit(d, inc[0], ft, (right - tx - 10) * k)
        d.text((right * k, (h / 2 - 7.5) * k), txt, font=ft, fill=inc[1], anchor="rm")
        dx_ = right - d.textlength(txt, font=ft) / k - 7
        d.ellipse([(dx_ - 3) * k, (h / 2 - 10.5) * k, (dx_ + 3) * k, (h / 2 - 4.5) * k], fill=inc[1])
    elif right - tx > 30:
        tag = fit(d, tag, ft, (right - tx) * k)
        d.text((right * k, (h / 2 - 7.5) * k), tag, font=ft, fill=GREY, anchor="rm")
    d.text((x * k, (h / 2 + 7.5) * k), fit(d, sub, f_sub, (right - x) * k), font=f_sub, fill=GREY, anchor="lm")
    return img.resize((int(W * UI), int(full_h * UI)), Image.LANCZOS)


# ---------------------------------------------------------------- EQ panel (glass, opens above the bar)
# ---------------------------------------------------------------- Claude usage card
# Reads Claude Code's own login token (~/.claude/.credentials.json, read-only; never refreshed or
# written here) and sends it only to api.anthropic.com. The usage endpoint is undocumented and
# may change; the status page (status.claude.com) is public.
USAGE_H = 80
OK_COL, WARN_COL, BAD_COL = (120, 220, 150), (240, 190, 90), (240, 115, 100)


class ClaudeUsage:
    def __init__(self):
        self.data = None          # dict: session/weekly (pct, resets datetime), status (indicator, text)
        self.error = None
        self.battery = False
        self.wake = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    def _get(self, url, headers=None):
        import urllib.request
        req = urllib.request.Request(url, headers={"User-Agent": "glass-media-bar", **(headers or {})})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))

    def fetch(self):
        out = dict(self.data or {})
        try:
            s = self._get("https://status.claude.com/api/v2/status.json")["status"]
            out["status"] = (s.get("indicator", "none"), s.get("description", ""))
        except Exception as e:
            out["status"] = ("unknown", "Status unknown")
        try:
            with open(os.path.expanduser(r"~\.claude\.credentials.json"), encoding="utf-8") as f:
                tok = json.load(f)["claudeAiOauth"]["accessToken"]
            u = self._get("https://api.anthropic.com/api/oauth/usage",
                          {"Authorization": "Bearer " + tok, "anthropic-beta": "oauth-2025-04-20"})
            for key, name in (("five_hour", "session"), ("seven_day", "weekly")):
                b = u.get(key) or {}
                ra = b.get("resets_at")
                ra = datetime.fromisoformat(ra).astimezone() if ra else None
                out[name] = (float(b.get("utilization") or 0), ra)
            self.error = None
        except Exception as e:
            code = getattr(e, "code", None)
            self.error = "Claude Code login expired" if code == 401 else "Usage unavailable"
            log(f"usage error: {type(e).__name__} {code or ''}")
        self.data = out

    def _loop(self):
        while True:
            try:
                self.fetch()
            except Exception:
                log("usage loop error: " + traceback.format_exc())
            wait = SETTINGS["claude_usage_refresh_seconds_battery" if self.battery
                            else "claude_usage_refresh_seconds"]
            self.wake.wait(float(wait))
            self.wake.clear()

    def view(self):
        d = self.data or {}
        return (d.get("status"), d.get("session"), d.get("weekly"), self.error)


def _pct_col(p):
    return OK_COL if p < 50 else WARN_COL if p < 80 else BAD_COL


def _fmt_reset(dt):
    if dt is None:
        return ""
    dt = dt + timedelta(seconds=30)   # API gives xx:59:59.7 -> show the round minute
    now = datetime.now().astimezone()
    if dt.date() == now.date():
        return "Resets " + dt.strftime("%H:%M")
    if (dt.date() - now.date()).days == 1:
        return "Resets Tomorrow " + dt.strftime("%H:%M")
    return "Resets " + dt.strftime("%b %d, %H:%M")


def render_usage(view):
    status, session, weekly, error = view
    k = UI * SS
    img, d = glass(int(W * k), int(USAGE_H * k), int(18 * k))
    f_title = font(FONT_SEMI, int(12.5 * k))
    f_small = font(FONT_REG, int(10 * k))
    d.text((PAD * k, 17 * k), "Claude", font=f_title, fill=WHITE, anchor="lm")
    if status:
        ind, text = status
        col = OK_COL if ind == "none" else WARN_COL if ind in ("minor", "maintenance") else \
            GREY if ind == "unknown" else BAD_COL
        tw = d.textlength(text, font=f_small) / k
        tx = W - PAD - tw
        d.text((tx * k, 17 * k), text, font=f_small, fill=GREY, anchor="lm")
        r = 3.2
        d.ellipse([(tx - 10 - r) * k, (17 - r) * k, (tx - 10 + r) * k, (17 + r) * k], fill=col)
    _draw_usage_body(d, k, view, 0)
    return img.resize((int(W * UI), int(USAGE_H * UI)), Image.LANCZOS)


USAGE_BODY_H = 48    # session / weekly rows (logical) when they sit under Clawd in one card
USAGE_MERGE_DY = CRAB_H + 10 - 41   # shifts the usage rows (label row at 41) to just under Clawd


def _draw_usage_body(d, k, view, dy):
    """Session / weekly columns of the usage card, shifted down by dy (logical px)."""
    status, session, weekly, error = view
    f_small = font(FONT_REG, int(10 * k))
    f_pct = font(FONT_SEMI, int(15 * k))
    f_tiny = font(FONT_REG, int(9.5 * k))
    colw = (W - 2 * PAD - 16) / 2
    if error and not session:
        d.text((PAD * k, (48 + dy) * k), error, font=f_small, fill=GREY, anchor="lm")
    for i, (label, val) in enumerate((("Session · 5h", session), ("Weekly", weekly))):
        if not val:
            continue
        x0 = PAD + i * (colw + 16)
        pct, ra = val
        d.text((x0 * k, (41 + dy) * k), label, font=f_small, fill=GREY, anchor="lm")
        d.text(((x0 + colw) * k, (41 + dy) * k), f"{pct:.0f}%", font=f_pct, fill=_pct_col(pct), anchor="rm")
        by = 54 + dy
        d.rounded_rectangle([x0 * k, by * k, (x0 + colw) * k, (by + 4) * k], radius=2 * k, fill=TRACK)
        fw = colw * max(0.0, min(1.0, pct / 100))
        if fw > 0.5:
            d.rounded_rectangle([x0 * k, by * k, (x0 + max(fw, 4)) * k, (by + 4) * k], radius=2 * k,
                                fill=_pct_col(pct))
        d.text((x0 * k, (68 + dy) * k), _fmt_reset(ra), font=f_tiny, fill=GREY, anchor="lm")
    if error and session:   # stale numbers: say so quietly
        d.text(((W - PAD) * k, (68 + dy) * k), "stale", font=f_tiny, fill=WARN_COL, anchor="rm")


def usage_incident(usage):
    """(text, colour) of a status.claude.com incident, or None (shown in Clawd's row)."""
    status = usage[0] if usage else None
    if not status or status[0] in ("none", "unknown"):
        return None
    return status[1], WARN_COL if status[0] in ("minor", "maintenance") else BAD_COL


EQP_H = 294
EQP_DB = 15                       # band sliders: +-15 dB
EQP_CHIPS = (38, 58)              # profile chips row
EQP_CURVE = (66, 110)             # mini response curve area
EQP_TRACK = (122, 220)            # slider track top / bottom (logical y)
EQP_ROWS = (236, 252, 267, 281)   # gain, freq, Q, type text rows
EQP_SAVE = (W - 128, 8, W - 88, 28)
EQP_NEW = (W - 82, 8, W - 42, 28)
EQP_CLOSE = (W - 22, 18)
EQ_TYPE_CYCLE = [2, 1, 3, 4, 5]
EQ_TYPE_NAME = {1: "LS", 2: "PK", 3: "HS", 4: "LP", 5: "HP"}


def _fmt_hz(f):
    return f"{f / 1000:.1f}k".replace(".0k", "k") if f >= 1000 else str(int(f))


class EQPanel:
    """Moondrop-style vertical sliders for the 8 PEQ bands + preamp. Live preview on the DAC."""

    def __init__(self, hweq):
        import dawn_eq
        self.hw = hweq
        hweq.reload()
        self.pressed = None
        self.drag_i = None
        self.cache = (None, None)
        self._load_current()

    def _load_current(self):
        import dawn_eq
        self.label, self.path = self.hw.profiles[self.hw.idx]
        self.locked = self.path in self.hw.locked
        self.preamp, self.bands = dawn_eq.parse_profile(self.path)
        self.dirty = False

    def chips(self):
        """[(x0, x1, label, path, locked, selected)] in logical units, fitted to the panel width."""
        out, x = [], PAD
        f = font(FONT_SEMI, 11)
        meas = ImageDraw.Draw(Image.new("L", (1, 1)))
        for label, path in self.hw.profiles:
            locked = path in self.hw.locked
            text = label if len(label) <= 12 else label[:11] + "…"
            w = meas.textlength(text, font=f) + 20 + (10 if locked else 0)
            if x + w > W - PAD:
                break
            out.append((x, x + w, text, path, locked, path == self.path))
            x += w + 6
        return out

    def choose(self, path):
        """Chip click: switch profile (unsaved edits are dropped) and load it into the DAC."""
        self.hw.select(path)
        self.hw.revert()
        self._load_current()

    # columns: 0 = preamp, 1..8 = bands
    @staticmethod
    def col_x(c):
        cw = (W - 2 * PAD) / 9
        return PAD + cw * (c + 0.5)

    @staticmethod
    def val_y(v, c):
        t0, t1 = EQP_TRACK
        if c == 0:  # preamp 0 .. -20
            return t0 + (-v / 20) * (t1 - t0)
        return (t0 + t1) / 2 - v / EQP_DB * (t1 - t0) / 2

    @staticmethod
    def y_val(y, c):
        t0, t1 = EQP_TRACK
        y = min(max(y, t0), t1)
        if c == 0:
            return -round((y - t0) / (t1 - t0) * 20 * 2) / 2
        return round(((t0 + t1) / 2 - y) / ((t1 - t0) / 2) * EQP_DB * 2) / 2

    def hit(self, x, y):
        def inr(r):
            return r[0] <= x <= r[2] and r[1] - 3 <= y <= r[3] + 3
        if inr(EQP_SAVE) and not self.locked:
            return ("save", None)
        if EQP_CHIPS[0] - 2 <= y <= EQP_CHIPS[1] + 2:
            for x0, x1, _, path, _, _ in self.chips():
                if x0 <= x <= x1:
                    return ("chip", path)
            return None
        if inr(EQP_NEW):
            return ("new", None)
        if (x - EQP_CLOSE[0]) ** 2 + (y - EQP_CLOSE[1]) ** 2 <= 13 ** 2:
            return ("close", None)
        cw = (W - 2 * PAD) / 9
        c = int((x - PAD) // cw)
        if not 0 <= c <= 8:
            return None
        if EQP_TRACK[0] - 10 <= y <= EQP_TRACK[1] + 10:
            return ("slider", c)
        g, f, q, t = EQP_ROWS
        if c and abs(y - g) <= 7:
            return ("toggle", c)
        if c and abs(y - f) <= 7:
            return ("freq", c)
        if c and abs(y - q) <= 7:
            return ("q", c)
        if c and abs(y - t) <= 7:
            return ("type", c)
        return None

    def set_slider(self, c, y):
        v = self.y_val(y, c)
        if c == 0:
            self.preamp = v
        else:
            b = self.bands[c - 1]
            b["gain"], b["on"] = v, True
        self.changed()

    def wheel(self, kind, c, up):
        if kind == "slider":
            if c == 0:
                self.preamp = max(-20.0, min(0.0, self.preamp + (0.5 if up else -0.5)))
            else:
                b = self.bands[c - 1]
                b["gain"] = max(-EQP_DB, min(EQP_DB, round((b["gain"] + (0.5 if up else -0.5)) * 2) / 2))
        elif kind == "freq":
            b = self.bands[c - 1]
            f = b["freq"] * (1.05 if up else 1 / 1.05)
            step = 1 if f < 100 else 5 if f < 1000 else 50 if f < 10000 else 100
            b["freq"] = int(max(20, min(20000, round(f / step) * step)))
        elif kind == "q":
            b = self.bands[c - 1]
            b["q"] = round(max(0.1, min(20.0, b["q"] * (1.1 if up else 1 / 1.1))), 2)
        else:
            return
        self.changed()

    def click(self, kind, c):
        if kind == "type":
            b = self.bands[c - 1]
            i = EQ_TYPE_CYCLE.index(b.get("type", 2)) if b.get("type", 2) in EQ_TYPE_CYCLE else 0
            b["type"] = EQ_TYPE_CYCLE[(i + 1) % len(EQ_TYPE_CYCLE)]
            self.changed()
        elif kind == "toggle":
            b = self.bands[c - 1]
            b["on"] = not b.get("on", True)
            self.changed()

    def changed(self):
        self.dirty = True
        self.hw.preview(self.bands, self.preamp)

    def save(self, path=None, name=None):
        import dawn_eq
        import shutil
        if path is None and self.locked:
            return   # default profiles are never overwritten
        path = path or self.path
        name = name or self.label
        if os.path.exists(path):
            vd = os.path.join(os.path.dirname(HERE), "versions", "eq-profiles")
            os.makedirs(vd, exist_ok=True)
            stem = os.path.splitext(os.path.basename(path))[0]
            shutil.copy2(path, os.path.join(vd, f"{stem}.{time.strftime('%Y%m%d-%H%M%S')}.txt"))
        with open(path, "w", encoding="utf-8") as f:
            f.write(dawn_eq.format_profile(name, self.preamp, self.bands))
        self.hw.select(path)
        self.label, self.path, self.dirty = name, path, False
        self.locked = path in self.hw.locked
        log(f"EQ panel: saved '{name}' -> {os.path.basename(path)}")

    def save_new(self, name):
        folder = os.path.dirname(self.path)
        nums = [int(f[:2]) for f in os.listdir(folder) if f[:2].isdigit()]
        slug = "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-")[:30] or "eq"
        self.save(os.path.join(folder, f"{max(nums, default=0) + 1:02d}-{slug}.txt"), name)

    def cancel(self):
        if self.dirty:
            self.hw.revert()

    # -- drawing
    def render(self, connected):
        key = (tuple(tuple(sorted(b.items())) for b in self.bands), self.preamp, self.label,
               self.dirty, self.pressed, self.drag_i, connected, tuple(self.hw.profiles), self.path)
        if self.cache[0] == key:
            return self.cache[1]
        import dawn_eq
        k = UI * SS

        def s(v):
            return v * k

        img, d = glass(int(W * k), int(EQP_H * k), int(s(22)))
        # header
        title = "EQ" + (" • chưa lưu" if self.dirty else (" · mặc định, khoá" if self.locked else ""))
        ft = font(FONT_SEMI, int(s(14)), title)
        d.text((s(PAD), s(18)), fit(d, title, ft, s(EQP_SAVE[0] - PAD - 6)), font=ft, fill=WHITE, anchor="lm")
        fb = font(FONT_SEMI, int(s(11)))
        # profile chips
        c0, c1 = EQP_CHIPS
        for x0, x1, text, path, locked, sel in self.chips():
            d.rounded_rectangle([s(x0), s(c0), s(x1), s(c1)], radius=s(10),
                                fill=(255, 255, 255, 230) if sel else (255, 255, 255, 30))
            col = (24, 26, 34) if sel else (225, 225, 232)
            tx = x0 + 10
            if locked:  # tiny padlock
                ly = (c0 + c1) / 2
                d.rounded_rectangle([s(tx), s(ly - 1), s(tx + 7), s(ly + 4)], radius=s(1), fill=col)
                d.arc([s(tx + 1.2), s(ly - 5), s(tx + 5.8), s(ly + 1)], 180, 360, fill=col,
                      width=max(1, int(s(1.2))))
                tx += 10
            d.text((s(tx), s((c0 + c1) / 2)), text, font=font(FONT_SEMI, int(s(11)), text),
                   fill=col, anchor="lm")
        buttons = [(EQP_NEW, "Mới", "new")] if self.locked else [(EQP_SAVE, "Lưu", "save"), (EQP_NEW, "Mới", "new")]
        for rect, txt, kind in buttons:
            on = (kind == "save" and self.dirty) or (kind == "new" and self.locked and self.dirty)
            fill = (255, 255, 255, 90 if self.pressed == kind else (70 if on else 34))
            d.rounded_rectangle([s(rect[0]), s(rect[1]), s(rect[2]), s(rect[3])], radius=s(10), fill=fill)
            d.text((s((rect[0] + rect[2]) / 2), s((rect[1] + rect[3]) / 2)), txt, font=fb,
                   fill=WHITE if on or kind == "new" else GREY, anchor="mm")
        cx, cy = EQP_CLOSE
        d.ellipse([s(cx - 10), s(cy - 10), s(cx + 10), s(cy + 10)],
                  fill=(255, 255, 255, 34) if self.pressed != "close" else (255, 90, 90, 120))
        o, lw = 3.4, max(1, int(s(1.6)))
        d.line([s(cx - o), s(cy - o), s(cx + o), s(cy + o)], fill=(215, 215, 222), width=lw)
        d.line([s(cx - o), s(cy + o), s(cx + o), s(cy - o)], fill=(215, 215, 222), width=lw)
        # mini response curve (20 Hz .. 20 kHz, +-15 dB)
        c0, c1 = EQP_CURVE
        mid = (c0 + c1) / 2
        d.line([s(PAD), s(mid), s(W - PAD), s(mid)], fill=(255, 255, 255, 40), width=max(1, int(s(0.8))))
        n = 90
        fs = [20 * 1000 ** (i / n) for i in range(n + 1)]
        db = dawn_eq.response_db(self.bands, fs, self.preamp)
        pts = [(s(PAD + (W - 2 * PAD) * i / n), s(mid - max(-EQP_DB, min(EQP_DB, v)) / EQP_DB * (c1 - c0) / 2))
               for i, v in enumerate(db)]
        d.line(pts, fill=WHITE, width=max(1, int(s(1.8))), joint="curve")
        # sliders
        fv = font(FONT_SEMI, int(s(10.5)))
        fl = font(FONT_REG, int(s(9.5)))
        t0, t1 = EQP_TRACK
        tw = 4
        for c in range(9):
            x = self.col_x(c)
            if c == 0:
                v, on, base = self.preamp, True, t0
            else:
                b = self.bands[c - 1]
                v, on, base = b["gain"], b.get("on", True), (t0 + t1) / 2
                if b.get("type", 2) in (4, 5):
                    v = 0.0
            col = WHITE if on else (255, 255, 255, 70)
            d.rounded_rectangle([s(x - tw / 2), s(t0), s(x + tw / 2), s(t1)], radius=s(tw / 2), fill=TRACK)
            y = self.val_y(v, c)
            ya, yb = sorted((base, y))
            if yb - ya > 0.5:
                d.rounded_rectangle([s(x - tw / 2), s(ya), s(x + tw / 2), s(yb)], radius=s(tw / 2), fill=col)
            r = 7 if self.drag_i == c else 6
            d.ellipse([s(x - r), s(y - r), s(x + r), s(y + r)], fill=col)
            g, f, q, t = EQP_ROWS
            if c == 0:
                d.text((s(x), s(g)), f"{self.preamp:.1f}", font=fv, fill=WHITE, anchor="mm")
                d.text((s(x), s(f)), "PRE", font=fl, fill=GREY, anchor="mm")
                continue
            b = self.bands[c - 1]
            d.text((s(x), s(g)), f"{b['gain']:+.1f}" if on else "tắt", font=fv,
                   fill=WHITE if on else GREY, anchor="mm")
            d.text((s(x), s(f)), _fmt_hz(b["freq"]), font=fl, fill=GREY, anchor="mm")
            d.text((s(x), s(q)), f"Q{b['q']:.2g}", font=fl, fill=GREY, anchor="mm")
            d.text((s(x), s(t)), EQ_TYPE_NAME.get(b.get("type", 2), "PK"), font=fl,
                   fill=(255, 255, 255, 110), anchor="mm")
        if not connected:
            d.text((s(W / 2), s(mid)), "Chưa cắm DAC", font=fv, fill=GREY, anchor="mm")
        out = img.resize((int(W * UI), int(EQP_H * UI)), Image.LANCZOS)
        self.cache = (key, out)
        return out


# ---------------------------------------------------------------- app
class App:
    def __init__(self):
        self.media = Media()
        self.eq = HardwareEQ()
        self.vol = Volume()
        self.vol_val = self.vol.get()
        self.drag = None
        self.pressed = None
        self.last_active = time.time()
        self.compact = False
        self.snap_pending = False
        self.agents = []
        self.agents_read = 0.0
        self.top_off = 0          # logical height of the agent panel + gap above the body
        self.body_cache = (None, None)
        self.fg_changed = False
        self.on_battery = on_battery()
        log(f"start, power: {'battery' if self.on_battery else 'AC'}")
        self.fix_at = 0
        self.backdrop = None
        self.backdrop_at = 0.0
        self.backdrop_key = None
        self.capture_ok = True
        self.mask_cache = (None, None)

        self.root = tk.Tk()
        r = self.root
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.configure(bg=KEY_HEX)
        # clear glass = per-pixel alpha layered window (the live desktop shows through, nothing
        # is captured). Tk's -alpha/-transparentcolor must then never be used (they break it).
        self.clear = float(SETTINGS["glass_blur"]) <= 0
        self.alpha = float(SETTINGS["opacity_idle"])
        self.last_frame = None
        if not self.clear:
            r.attributes("-transparentcolor", KEY_HEX)
            r.attributes("-alpha", SETTINGS["opacity_idle"])
        self.pw, self.ph = int(W * UI), int(H * UI)

        # place bottom-right of the work area
        rect = wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0)  # SPI_GETWORKAREA
        x = rect.right - self.pw - int(24 * UI)
        y = rect.bottom - self.ph - int(16 * UI)
        r.geometry(f"{self.pw}x{self.ph}+{x}+{y}")
        self.anchor = (x + self.pw, y + self.ph)   # bottom-right corner stays put on resize

        self.label = tk.Label(r, bd=0, highlightthickness=0, bg=KEY_HEX)
        self.label.place(x=0, y=0, relwidth=1, relheight=1)
        self.label.bind("<Button-1>", self.on_press)
        self.label.bind("<B1-Motion>", self.on_motion)
        self.label.bind("<ButtonRelease-1>", self.on_release)
        self.label.bind("<MouseWheel>", self.on_wheel)
        self.label.bind("<Button-3>", self.on_right)
        self.eqp = None           # glass EQ panel (open = shown above the bar)
        self.ag_off = 0.0
        self.morphing = False     # a fade-out / switch / fade-in layout transition is running
        self.lid = None
        if SETTINGS.get("lid_switch", True):
            self.lid = saver_link()
        self.wifi = None
        if SETTINGS.get("phone_wifi", True):
            pw = PhoneWifi(SETTINGS["phone_wifi_dir"])
            self.wifi = pw if pw.available() else None
        self.usage = None
        self.usage_cache = (None, None)
        if SETTINGS.get("claude_usage", True):
            try:
                self.usage = ClaudeUsage()
                self.usage.battery = self.on_battery
            except Exception:
                log("usage init error: " + traceback.format_exc())

        r.update_idletasks()
        try:  # no focus stealing, hide from Alt+Tab
            hwnd = ctypes.windll.user32.GetParent(r.winfo_id()) or r.winfo_id()
            ex = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
            ctypes.windll.user32.SetWindowLongW(hwnd, -20, ex | 0x08000000 | 0x80
                                                | (0x80000 if self.clear else 0))   # WS_EX_LAYERED
            self.lhwnd = hwnd
        except Exception:
            log("window style error: " + traceback.format_exc())
        try:  # exclude the bar from screen capture so we can screenshot what is behind it
            hwnd = ctypes.windll.user32.GetParent(r.winfo_id()) or r.winfo_id()
            u32 = ctypes.windll.user32
            u32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
            if self.clear:
                self.capture_ok = False   # clear glass needs no backdrop capture
            if self.clear and not SETTINGS.get("hide_from_screenshots", True):
                pass                      # user wants the bar visible in screenshots
            elif not u32.SetWindowDisplayAffinity(hwnd, 0x11):  # WDA_EXCLUDEFROMCAPTURE
                self.capture_ok = False
                log(f"SetWindowDisplayAffinity failed ({ctypes.GetLastError()}): bar shows in screenshots")
        except Exception:
            self.capture_ok = False

        try:
            self.hook_display_events()
        except Exception:
            log("hook_display_events error: " + traceback.format_exc())
        self.draw()
        self.tick()
        self.fade()

    # -- drawing
    def eq_view(self):
        """(label, connected, busy) for the EQ pill, or None to hide it (no profiles)."""
        if not self.eq.profiles:
            return None
        label = self.eq.label()
        return (label, self.eq.connected, self.eq.busy, label.lower() in ("phẳng", "phang", "flat"),
                time.time() < getattr(self, "eq_toast_until", 0))

    def lid_view(self):
        """(mode, saver running, toast) for the lid switch, or None to hide it."""
        if self.lid is None:
            return None
        return (self.lid.mode(), self.lid.running(), time.time() < getattr(self, "lid_toast_until", 0))

    def body(self):
        st = self.media.state
        pos = st["pos"] + (time.time() - st["stamp"] if st["playing"] else 0)
        if self.compact:  # compact view shows no time/volume: don't redraw every second
            key = (True, st["active"], st["title"], st["playing"])
        else:
            key = (False, st["active"], st["title"], st["artist"], st["playing"], int(pos),
                   st["dur"], round(self.vol_val, 3), self.pressed,
                   st.get("repeat"), st.get("repeat_ok"), self.eq_view(), self.lid_view(),
                   self.wifi.view() if self.wifi else None)
        if self.body_cache[0] != key:
            img = render_compact(st) if self.compact else render(st, self.vol_val, self.pressed,
                                                                 self.eq_view(), self.lid_view(),
                                                                                 self.wifi.view() if self.wifi else None)
            self.body_cache = (key, img)
        return self.body_cache[1]

    def grab_backdrop(self):
        """Screenshot of what is behind the window (the window itself is excluded from capture)."""
        if not self.capture_ok:
            return
        try:
            from PIL import ImageGrab
            ax, ay = self.anchor
            box = (ax - self.pw, ay - self.ph, ax, ay)
            shot = ImageGrab.grab(bbox=box, all_screens=True)
            self.backdrop = make_backdrop(shot, self.media.state.get("tint") or DEFAULT_TINT)
            self.backdrop_at = time.time()
            self.backdrop_key = (box, self.media.state.get("tint"))
        except Exception as e:
            # e.g. "screen grab failed" right after resume: keep the old backdrop, retry later
            self.backdrop_at = time.time()
            log(f"backdrop error: {e}")

    def layout_height(self):
        """Pixel height draw() would give the window for the current state."""
        gap = int(GAP * UI)
        h = 0
        if self.agents:      # Clawd card, with the usage rows inside it when usage is on
            h += int(crab_card_height(self.usage is not None) * UI) + gap
        elif self.usage is not None:
            h += int(USAGE_H * UI) + gap
        if self.eqp is not None and not self.compact:
            h += int(EQP_H * UI) + gap
        return h + int((COMPACT_H if self.compact else H) * UI)

    def set_clip(self, top, bottom):
        """Clip the window to rows [top, bottom) with rounded ends; None = no clip."""
        u32, gdi = ctypes.windll.user32, ctypes.windll.gdi32
        gdi.CreateRoundRectRgn.restype = ctypes.c_void_p
        u32.SetWindowRgn.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
        hwnd = getattr(self, "lhwnd", None) or getattr(self, "hwnd", None)
        if not hwnd:
            return
        if top is None:
            u32.SetWindowRgn(hwnd, None, True)
            return
        r = int(COMPACT_H * UI)
        rgn = gdi.CreateRoundRectRgn(0, int(top), self.pw + 1, int(bottom) + 1, r, r)
        if rgn and not u32.SetWindowRgn(hwnd, rgn, True):   # on success Windows owns it
            gdi.DeleteObject.argtypes = [ctypes.c_void_p]
            gdi.DeleteObject(rgn)

    def draw(self):
        if getattr(self, "draw_hold", False):   # roll-up animation in progress
            return
        body = self.body()
        body_r = COMPACT_H / 2 if self.compact else RADIUS
        body_h = COMPACT_H if self.compact else H
        # stacked glass cards, top to bottom: agents list, EQ panel, the bar itself
        cards, layers = [], []
        ly, py = 0.0, 0    # logical y / pixel y of the next card
        self.ag_off = 0.0
        if self.agents:   # one Claude card: Clawd on top, usage rows (if on) underneath
            now = time.time()
            uv = self.usage.view() if self.usage is not None else None
            panel = render_agents(self.agents, now, getattr(self, "crab_info_until", 0) > now, uv)
            ah = crab_card_height(uv is not None)
            cards.append((ly, ah, 18 if uv is not None else CRAB_H / 2))
            layers.append((panel, py))
            ly += ah + GAP
            py += panel.height + int(GAP * UI)
            self.ag_off = ly
        elif self.usage is not None:   # stays open even when the media bar is collapsed
            uv = self.usage.view()
            if self.usage_cache[0] != uv:
                self.usage_cache = (uv, render_usage(uv))
            panel = self.usage_cache[1]
            cards.append((ly, USAGE_H, 18))
            layers.append((panel, py))
            ly += USAGE_H + GAP
            py += panel.height + int(GAP * UI)
            self.ag_off = ly          # (also the top of the EQ panel below)
        if self.eqp is not None and not self.compact:
            panel = self.eqp.render(self.eq.connected)
            cards.append((ly, EQP_H, 22))
            layers.append((panel, py))
            ly += EQP_H + GAP
            py += panel.height + int(GAP * UI)
        self.top_off = ly
        cards.append((ly, body_h, body_r))
        layers.append((body, py))
        w = body.width
        h = layers[-1][1] + body.height
        resized = (w, h) != (self.pw, self.ph)
        if resized:
            ax, ay = self.anchor
            x0, y0 = ax - self.pw, ay - self.ph       # old rect
            rect = self.work_area()
            # grow/shrink away from the nearest screen edge: keep that side fixed
            nx = x0 if x0 - rect.left < rect.right - ax else ax - w
            ny = y0 if y0 - rect.top < rect.bottom - ay else ay - h
            if self.snap_pending:  # just collapsed: tuck the pill against the nearest edge
                self.snap_pending = False
                m = int(8 * UI)
                d = {"l": nx - rect.left, "r": rect.right - (nx + w),
                     "t": ny - rect.top, "b": rect.bottom - (ny + h)}
                edge = min(d, key=d.get)
                if edge == "l":
                    nx = rect.left + m
                elif edge == "r":
                    nx = rect.right - w - m
                elif edge == "t":
                    ny = rect.top + m
                else:
                    ny = rect.bottom - h - m
            nx = min(max(nx, rect.left), rect.right - w)
            ny = min(max(ny, rect.top), rect.bottom - h)
            self.pw, self.ph = w, h
            self.anchor = (nx + w, ny + h)
            self.root.geometry(f"{w}x{h}+{nx}+{ny}")
        if self.clear:
            # live see-through glass: tint at glass_opacity inside the cards, transparent outside
            tint = self.media.state.get("tint") or DEFAULT_TINT
            mask_key = (w, h, tuple(cards))
            if self.mask_cache[0] != mask_key:
                self.mask_cache = (mask_key, card_mask(w, h, cards))
            frame = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            fill = Image.new("RGBA", (w, h), tuple(tint) + (int(255 * float(SETTINGS["glass_opacity"])),))
            frame.paste(fill, (0, 0), self.mask_cache[1])
            for layer, y in layers:
                frame.alpha_composite(layer, (0, y))
            self.last_frame = frame
            self.push_layered()
            return
        ax, ay = self.anchor
        key = ((ax - w, ay - h, ax, ay), self.media.state.get("tint"))
        refresh = float(SETTINGS["blur_refresh_seconds_battery" if self.on_battery
                                 else "blur_refresh_seconds"])
        frosted = not (self.on_battery and not SETTINGS["frosted_glass_on_battery"])
        if frosted and (self.backdrop is None or key != self.backdrop_key
                or (refresh > 0 and time.time() - self.backdrop_at > refresh)) and self.drag != "move":
            self.grab_backdrop()
        if frosted and self.backdrop is not None and self.backdrop.size == (w, h):
            rkey = (id(self.backdrop), tuple(cards))
            if getattr(self, "refr_cache", (None,))[0] != rkey:
                self.refr_cache = (rkey, refract(self.backdrop, cards, w, h))
            base = self.refr_cache[1]
        else:
            base = Image.new("RGB", (w, h), self.media.state.get("tint") or DEFAULT_TINT)
        mask_key = (w, h, tuple(cards))
        if self.mask_cache[0] != mask_key:
            self.mask_cache = (mask_key, card_mask(w, h, cards))
        img = Image.new("RGB", (w, h), KEY)
        img.paste(base, (0, 0), self.mask_cache[1])
        for layer, y in layers:
            img.paste(layer, (0, y), layer)
        self.photo = ImageTk.PhotoImage(img)
        self.label.configure(image=self.photo)

    def work_area(self):
        """Work area of the monitor the bar is on (falls back to the primary one)."""
        u32 = ctypes.windll.user32
        rect = wintypes.RECT()
        try:
            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                            ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
            u32.MonitorFromWindow.restype = ctypes.c_void_p
            u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
            u32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            hwnd = getattr(self, "hwnd", None) or u32.GetParent(self.root.winfo_id())
            mon = u32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if mon and u32.GetMonitorInfoW(mon, ctypes.byref(mi)):
                return mi.rcWork
        except Exception:
            log("work_area error: " + traceback.format_exc())
        u32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0)
        return rect

    def hook_display_events(self):
        """Subclass the window proc: react only when the display or power source changes."""
        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                                     wintypes.WPARAM, wintypes.LPARAM)
        u32 = ctypes.windll.user32
        u32.SetWindowLongPtrW.restype = ctypes.c_void_p
        u32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        u32.CallWindowProcW.restype = ctypes.c_ssize_t
        u32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT,
                                        wintypes.WPARAM, wintypes.LPARAM]
        hwnd = u32.GetParent(self.root.winfo_id()) or self.root.winfo_id()

        def proc(h, msg, wp, lp):
            # WM_DISPLAYCHANGE, or WM_POWERBROADCAST + PBT_APMPOWERSTATUSCHANGE (plug/unplug)
            if msg == 0x007E or (msg == 0x0218 and wp == 0x000A):
                self.fix_at = time.time() + 1.5  # handled in tick(); let the switch settle
            return u32.CallWindowProcW(self._old_proc, h, msg, wp, lp)

        self._new_proc = WNDPROC(proc)  # keep a reference or it gets garbage-collected
        self._old_proc = u32.SetWindowLongPtrW(hwnd, -4, ctypes.cast(self._new_proc, ctypes.c_void_p))
        self.hwnd = hwnd

        # foreground-window changes (event, not polling): re-assert topmost / un-hide
        WINEVENTPROC = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
                                          wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)

        def on_fg(hook, event, h, obj, child, thread, ms):
            self.fg_changed = True

        self._fg_proc = WINEVENTPROC(on_fg)
        # EVENT_SYSTEM_FOREGROUND (3) and EVENT_SYSTEM_MINIMIZEEND (0x17), out-of-context
        self._fg_hook = u32.SetWinEventHook(0x0003, 0x0003, 0, self._fg_proc, 0, 0, 0)
        self._min_hook = u32.SetWinEventHook(0x0017, 0x0017, 0, self._fg_proc, 0, 0, 0)

    def ensure_on_top(self):
        u32 = ctypes.windll.user32
        h = self.hwnd
        lost = []
        if not u32.IsWindowVisible(h):
            lost.append("hidden")
        if u32.IsIconic(h):
            lost.append("minimized")
        if not (u32.GetWindowLongW(h, -20) & 0x8):
            lost.append("not-topmost")
        if lost:
            log("bar lost " + ",".join(lost) + " -> restoring")
            if "hidden" in lost or "minimized" in lost:
                u32.ShowWindow(h, 4)  # SW_SHOWNOACTIVATE
        # Windows sometimes keeps the TOPMOST flag but stacks the bar under normal windows
        # (seen with Zalo): then clicks fall through. Probe the middle of the bar body;
        # if another window owns that point, drop and re-add topmost to really re-stack.
        covered = False
        try:
            u32.WindowFromPoint.restype = wintypes.HWND
            u32.GetAncestor.restype = wintypes.HWND
            r = wintypes.RECT()
            u32.GetWindowRect(h, ctypes.byref(r))
            pt = wintypes.POINT((r.left + r.right) // 2, r.bottom - int(COMPACT_H * UI / 2))
            hit = u32.WindowFromPoint(pt)
            covered = bool(hit) and u32.GetAncestor(hit, 2) != h
        except Exception:
            pass
        if covered:
            cls = ctypes.create_unicode_buffer(64)
            u32.GetClassNameW(u32.GetAncestor(hit, 2), cls, 64)
            if cls.value != getattr(self, "cover_cls", None) or time.time() - getattr(self, "cover_log", 0) > 60:
                log(f"bar covered by {cls.value} -> re-stacking")   # at most once a minute per window
                self.cover_cls, self.cover_log = cls.value, time.time()
            u32.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010)   # HWND_NOTOPMOST
        if not u32.SetWindowPos(h, HWND_TOPMOST, 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010):
            log(f"SetWindowPos topmost failed: {ctypes.GetLastError()}")

    def keep_visible(self):
        """Pull the bar back on-screen after a resolution change and re-assert topmost."""
        try:
            rect = wintypes.RECT()
            ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0)
            ax, ay = self.root.winfo_x() + self.pw, self.root.winfo_y() + self.ph
            self.anchor = (ax, ay)
            m = int(8 * UI)
            nx = min(max(ax, rect.left + self.pw + m), rect.right - m)
            ny = min(max(ay, rect.top + self.ph + m), rect.bottom - m)
            if (nx, ny) != (ax, ay):
                self.anchor = (nx, ny)
                self.root.geometry(f"+{nx - self.pw}+{ny - self.ph}")
                log(f"moved back on-screen to {nx},{ny}")
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            # HWND_TOPMOST, SWP_NOMOVE|SWP_NOSIZE|SWP_NOACTIVATE
            ctypes.windll.user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010)
        except Exception:
            log("keep_visible error: " + traceback.format_exc())

    def tick(self):
        """Guarded main loop: an exception must never stop the loop (= frozen bar)."""
        now = time.time()
        last = getattr(self, "tick_at", now)
        if now - last > 2.0:   # main thread was blocked: log it so freezes can be traced
            log(f"stall: main loop blocked {now - last:.1f}s")
        self.tick_at = now
        # watchdog: a roll animation never takes more than ~0.3 s
        if self.morphing:
            if not getattr(self, "morph_at", 0):
                self.morph_at = now
            elif now - self.morph_at > 2.0:
                log("watchdog: animation stuck -> reset")
                self.morphing = self.draw_hold = False
                self.morph_at = 0
                try:
                    self.set_clip(None, None)
                except Exception:
                    pass
        else:
            self.morph_at = 0
        try:
            self._tick()
        except Exception:
            log("tick error: " + traceback.format_exc())
            self.root.after(500, self.tick)

    def _tick(self):
        now = time.time()
        if self.wifi is not None and self.wifi.view()[1]:
            self.last_active = now     # stay expanded until the result has been shown
        if now - self.agents_read >= 1.0:
            self.agents = read_agents()
            self.agents_read = now
            # poll the power source too: the power-change message can be missed across sleep
            ob = on_battery()
            if ob != self.on_battery:
                self.on_battery = ob
                log(f"power (poll): {'battery' if ob else 'AC'}")
                if self.usage is not None:
                    self.usage.battery = ob
            if self.drag != "vol":
                self.vol_val = self.vol.get()
        # also every 2 s: other always-on-top windows (and new tabs/popups that don't change
        # the foreground) can stack above the bar without firing a foreground event
        if getattr(self, "hwnd", None) and (self.fg_changed or now - getattr(self, "top_at", 0) > 2):
            self.fg_changed = False
            self.top_at = now
            try:
                self.ensure_on_top()
            except Exception:
                log("ensure_on_top error: " + traceback.format_exc())
        if self.fix_at and now >= self.fix_at and not self.drag:
            self.fix_at = 0
            self.on_battery = on_battery()
            log(f"power: {'battery' if self.on_battery else 'AC'}")
            if self.usage is not None:
                self.usage.battery = self.on_battery
                self.usage.wake.set()   # after resume: refresh soon
            log("display/power change: checking position")
            self.keep_visible()
        try:
            MEDIA_PLAYING["on"] = bool(self.media.state.get("playing"))
        except Exception:
            MEDIA_PLAYING["on"] = False
        self.draw()
        running = any(a.get("state") in ("running", "needs") for a in self.agents)
        lively = self.agents and (running or now < CRAB_TAP["until"]
                                  or crab_mood(pick_agent(self.agents), now) == "happy")
        if lively:
            fps = SETTINGS["anim_fps_battery" if self.on_battery else "anim_fps"]
            delay = int(1000 / max(1, fps))
        elif self.agents:      # idle / sleepy Clawd: blinks and "z" at a calm rate
            delay = 500 if self.on_battery else 125
        else:
            delay = 1000 if self.compact else 500
        self.root.after(delay, self.tick)

    def fade(self):
        try:
            self._fade()
        except Exception:
            log("fade error: " + traceback.format_exc())
            self.root.after(250, self.fade)

    def _fade(self):
        px, py = self.root.winfo_pointerx(), self.root.winfo_pointery()
        rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
        over = rx <= px < rx + self.pw and ry <= py < ry + self.ph
        now = time.time()
        if over or self.drag:
            self.last_active = now
        collapse = float(SETTINGS["collapse_after_seconds"])
        hide_eq = float(SETTINGS.get("eq_panel_hide_after_seconds", 15))
        if (self.eqp is not None and not self.morphing and hide_eq > 0 and now - self.last_active > hide_eq
                and not self.eqp.dirty and not getattr(self, "asking", False)):
            def close_eq():
                if self.eqp is not None:   # untouched and nothing unsaved: tuck the EQ panel away
                    self.eqp.cancel()
                    self.eqp = None
            self.morph(close_eq)
        # collapsed: only hovering the song pill itself (not the usage card) expands it
        over_body = over and py - ry >= self.top_off * UI
        if self.morphing:
            pass
        elif self.compact and (over_body or self.drag):
            self.morph(lambda: setattr(self, "compact", False), fast=True)
        elif (not self.compact and collapse > 0 and now - self.last_active > collapse
              and self.eqp is None):   # never collapse while the EQ panel is open
            def shrink():
                self.compact = True
                self.snap_pending = True
            self.morph(shrink)
        if self.morphing:
            self.root.after(40, self.fade)
            return
        dim_after = float(SETTINGS["dim_after_seconds"])
        if over or self.drag:
            target = SETTINGS["opacity_hover"]
        elif dim_after > 0 and now - self.last_active > dim_after:
            target = SETTINGS["opacity_dim"]
        else:
            target = SETTINGS["opacity_idle"]
        cur = self.get_alpha()
        if abs(target - cur) > 0.01:
            self.set_alpha(cur + (target - cur) * 0.35)
            self.root.after(40, self.fade)   # animating the fade: smooth
        else:
            self.root.after(250, self.fade)  # idle: just watch for the pointer

    # -- interaction
    def hit(self, x, y):
        cx, cy = CLOSE_C
        if (x - cx) ** 2 + (y - cy) ** 2 <= (CLOSE_R + 4) ** 2:
            return "close"
        ev = self.eq_view()
        if self.lid is not None:
            lx, ly = lid_c(ev is not None)
            if (x - lx) ** 2 + (y - ly) ** 2 <= (CLOSE_R + 3) ** 2:
                return "lid"
        if self.wifi is not None:
            wx, wy = wifi_c(ev is not None, self.lid is not None)
            if (x - wx) ** 2 + (y - wy) ** 2 <= (CLOSE_R + 3) ** 2:
                return "wifi"
        if ev is not None:
            ex, ey = EQEDIT_C
            if (x - ex) ** 2 + (y - ey) ** 2 <= (CLOSE_R + 3) ** 2:
                return "eqedit"
            if (x - EQ_X) ** 2 + (y - CTRL_Y) ** 2 <= LOOP_R ** 2:
                return "eq"
        if (x - LOOP_X) ** 2 + (y - CTRL_Y) ** 2 <= LOOP_R ** 2:
            return "loop"
        for name, bx in (("prev", PREV_X), ("play", PLAY_X), ("next", NEXT_X)):
            if (x - bx) ** 2 + (y - CTRL_Y) ** 2 <= 28 ** 2:
                return name
        if PAD - 6 <= x <= W - PAD + 6 and PROG_Y - 10 <= y <= PROG_Y + 10:
            return "seek"
        if VOL_X0 - 8 <= x <= VOL_X1 + 8 and VOL_Y - 12 <= y <= VOL_Y + 12:
            return "vol"
        return None

    def set_vol_from(self, x):
        self.vol_val = max(0.0, min(1.0, (x - VOL_X0) / (VOL_X1 - VOL_X0)))
        self.vol.set(self.vol_val)

    def eq_hit(self, e):
        """(kind, column, panel_y) if the event is inside the EQ panel, else None."""
        if self.eqp is None or self.compact:
            return None
        py = e.y / UI - self.ag_off
        if 0 <= py <= EQP_H:
            return self.eqp.hit(e.x / UI, py), py
        return None

    def on_press(self, e):
        eh = self.eq_hit(e)
        if eh is not None:
            hit, py = eh
            p = self.eqp
            if hit is None:
                self.drag = "move"
                self.off = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())
                return
            kind, c = hit
            if kind == "slider":
                self.drag = "eqslider"
                p.drag_i = c
                p.set_slider(c, py)
            elif kind in ("type", "toggle"):
                p.click(kind, c)
            elif kind == "chip":
                p.choose(c)
            elif kind in ("save", "new", "close"):
                p.pressed = kind
            self.draw()
            return
        x, y = e.x / UI, e.y / UI - self.top_off
        if y < 0:  # crab card: the "x" dismisses a finished/idle session, otherwise drag
            in_row = e.y / UI < CRAB_H          # Clawd's row (usage rows below it only drag)
            a = pick_agent(self.agents) if self.agents and in_row else None
            if a is not None and a.get("state") in ("done", "ready") and x > W - PAD - 24:
                try:
                    os.remove(a["path"])
                except OSError:
                    pass
                self.agents = read_agents()
                self.draw()
                return
            self.crab_press = (e.x_root, e.y_root) if a is not None else None   # tap = info view
            h = None
        elif self.compact:
            h = None
        else:
            h = self.hit(x, y)
        self.pressed = h if h in ("close", "prev", "play", "next", "loop", "eq", "eqedit", "lid", "wifi") else None
        if h == "vol":
            self.drag = "vol"
            self.set_vol_from(x)
        elif h == "seek":
            st = self.media.state
            if st["dur"] > 0:
                frac = max(0.0, min(1.0, (x - PAD) / (W - 2 * PAD)))
                self.media.cmd("seek", frac * st["dur"])
                st["pos"], st["stamp"] = frac * st["dur"], time.time()
        elif h is None:
            self.drag = "move"
            self.off = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())
        self.draw()

    def on_motion(self, e):
        self.last_active = time.time()
        if self.drag == "eqslider" and self.eqp is not None:
            self.eqp.set_slider(self.eqp.drag_i, e.y / UI - self.ag_off)
            self.draw()
        elif self.drag == "vol":
            self.set_vol_from(e.x / UI)
            self.draw()
        elif self.drag == "move":
            nx, ny = e.x_root - self.off[0], e.y_root - self.off[1]
            # keep the whole bar inside the work area while dragging
            rect = wintypes.RECT()
            ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0)
            nx = min(max(nx, rect.left), rect.right - self.pw)
            ny = min(max(ny, rect.top), rect.bottom - self.ph)
            self.root.geometry(f"+{nx}+{ny}")
            self.anchor = (nx + self.pw, ny + self.ph)

    def on_release(self, e):
        if self.eqp is not None and (self.eqp.pressed or self.drag == "eqslider"):
            p = self.eqp
            eh = self.eq_hit(e)
            act = p.pressed if eh and eh[0] and eh[0][0] == p.pressed else None
            p.pressed, p.drag_i, self.drag = None, None, None
            if act == "save":
                p.save()
            elif act == "new":
                self.eq_save_new()
            elif act == "close":
                def close_eq():
                    p.cancel()
                    self.eqp = None
                self.morph(close_eq)
                return
            self.draw()
            return
        cp, self.crab_press = getattr(self, "crab_press", None), None
        if cp and abs(e.x_root - cp[0]) <= 4 and abs(e.y_root - cp[1]) <= 4:
            now = time.time()
            self.crab_info_until = 0 if getattr(self, "crab_info_until", 0) > now else now + 8
            try:   # Clawd reacts to the tap (random mood; 3 quick taps dizzy, 5 party)
                if not hasattr(self, "pokes"):
                    self.pokes = _clawd.Pokes()
                st = self.media.state
                ps = _PowerStatus()
                ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(ps))
                charging = ps.ACLineStatus == 1 and ps.BatteryLifePercent <= 100 and bool(ps.BatteryFlag & 8)
                five = None
                if self.usage is not None:
                    five = ((getattr(self.usage, "data", None) or {}).get("session") or (None,))[0]
                env = {"music": (st.get("artist") or st.get("title")) if st.get("playing") else "",
                       "charging": charging, "battery": ps.BatteryLifePercent, "five_pct": five}
                mood, until, _quip = self.pokes.poke(now, env)
                CRAB_TAP["mood"], CRAB_TAP["until"] = mood, until
                if mood in ("dizzy", "party"):
                    self.crab_info_until = 0     # secret moods: keep the card on Clawd's state
            except Exception:
                log("poke error: " + traceback.format_exc())
        h = self.hit(e.x / UI, e.y / UI - self.top_off)
        if self.pressed and h == self.pressed:
            if self.pressed == "close":
                self.root.destroy()
                sys.exit(0)
            if self.pressed == "eq":
                self.eq.next()
                self.eq_toast_until = time.time() + 2.0
                self.lid_toast_until = 0
            elif self.pressed == "eqedit":
                self.open_editor()
            elif self.pressed == "lid":
                try:
                    self.lid.cycle()
                except OSError as ex:
                    log(f"lid switch error: {ex}")
                self.lid_toast_until = time.time() + 2.0
                self.eq_toast_until = 0
            elif self.pressed == "wifi":
                self.wifi.start()
            else:
                self.media.cmd(self.pressed)
        self.pressed = None
        self.drag = None
        self.draw()

    def on_right(self, e):
        """Right-click the EQ pill: open the EQ editor."""
        if self.compact or self.hit(e.x / UI, e.y / UI - self.top_off) not in ("eq", "eqedit"):
            return
        self.open_editor()

    def get_alpha(self):
        return self.alpha if self.clear else float(self.root.attributes("-alpha"))

    def set_alpha(self, a):
        if self.clear:
            self.alpha = a
            self.push_layered()
        else:
            self.root.attributes("-alpha", a)

    def push_layered(self):
        """Hand the RGBA frame to Windows as the window's per-pixel-alpha image."""
        f = self.last_frame
        hwnd = getattr(self, "lhwnd", None)
        if f is None or not hwnd:
            return
        from PIL import ImageChops
        w, h = f.size
        r_, g_, b_, a_ = f.split()
        r_, g_, b_ = (ImageChops.multiply(c, a_) for c in (r_, g_, b_))   # premultiplied alpha
        data = Image.merge("RGBA", (b_, g_, r_, a_)).tobytes()            # BGRA byte order
        u32, gdi = ctypes.windll.user32, ctypes.windll.gdi32

        class BMIH(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                        ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                        ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long),
                        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

        class BLEND(ctypes.Structure):
            _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte),
                        ("alpha", ctypes.c_ubyte), ("fmt", ctypes.c_ubyte)]

        # 64-bit handles: every handle-taking call needs argtypes, or a big handle
        # value raises OverflowError (and used to leak the screen DC every frame)
        gdi.CreateCompatibleDC.restype = ctypes.c_void_p
        gdi.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
        gdi.CreateDIBSection.restype = ctypes.c_void_p
        gdi.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT,
                                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
        gdi.SelectObject.restype = ctypes.c_void_p
        gdi.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        gdi.DeleteObject.argtypes = [ctypes.c_void_p]
        gdi.DeleteDC.argtypes = [ctypes.c_void_p]
        u32.GetDC.restype = ctypes.c_void_p
        u32.ReleaseDC.argtypes = [wintypes.HWND, ctypes.c_void_p]
        u32.UpdateLayeredWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                                            ctypes.c_void_p, wintypes.DWORD]
        bmi = BMIH(ctypes.sizeof(BMIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        screen = mem = bmp = None
        try:
            screen = u32.GetDC(None)
            mem = gdi.CreateCompatibleDC(screen)
            bmp = gdi.CreateDIBSection(screen, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
            if not (mem and bmp and bits):
                raise OSError("GDI allocation failed")
            ctypes.memmove(bits, data, len(data))
            old = gdi.SelectObject(mem, bmp)
            size = wintypes.SIZE(w, h)
            src = wintypes.POINT(0, 0)
            blend = BLEND(0, 0, max(0, min(255, int(self.alpha * 255))), 1)   # AC_SRC_OVER, AC_SRC_ALPHA
            # always give the position too: otherwise a size change keeps the old top-left
            # and the window grows off the bottom/right of the screen
            if (w, h) == (self.pw, self.ph):
                dst = wintypes.POINT(self.anchor[0] - w, self.anchor[1] - h)
                pdst = ctypes.byref(dst)
            else:
                pdst = None
            ok = u32.UpdateLayeredWindow(hwnd, screen, pdst, ctypes.byref(size), mem, ctypes.byref(src),
                                         0, ctypes.byref(blend), 2)          # ULW_ALPHA
            if not ok and not getattr(self, "ulw_warned", False):
                self.ulw_warned = True
                log(f"UpdateLayeredWindow failed: {ctypes.GetLastError()}")
            gdi.SelectObject(mem, old)
        finally:
            if bmp:
                gdi.DeleteObject(bmp)
            if mem:
                gdi.DeleteDC(mem)
            if screen:
                u32.ReleaseDC(None, screen)

    def morph(self, change, fast=False):
        """Smooth layout switch: quick fade out, apply `change` + redraw while invisible,
        then ease back in (the window resize/jump is hidden instead of popping)."""
        if self.morphing:
            change()
            self.draw()
            return
        # roll like a blind: the window grows/shrinks gradually from its anchored edge
        self.morphing = True
        dur = 0.13 if fast else 0.18                  # seconds; progress follows the clock,
        ease = lambda t: t * t * (3 - 2 * t)          # so a slow frame never stretches it
        t0 = [0.0]

        def prog():
            return min(1.0, (time.time() - t0[0]) / dur)
        old_h = self.ph
        old_top = self.anchor[1] - self.ph             # screen y of the old window top
        rect = self.work_area()
        top_fixed = old_top - rect.top < rect.bottom - self.anchor[1]   # same rule as draw()

        def finish(redraw=True):
            self.draw_hold = False
            try:
                if redraw:        # draw the final layout first, then drop the clip (no flash)
                    self.draw()
                self.set_clip(None, None)
                self.ensure_on_top()     # resize/region change: put it back on top right away
            except Exception:
                log("morph error: " + traceback.format_exc())
            self.morphing = False

        try:
            change()
            new_h = self.layout_height()
        except Exception:
            log("morph error: " + traceback.format_exc())
            finish()
            return

        if new_h < old_h:      # roll up the old content, then switch
            self.draw_hold = True

            def up():
                p = prog()
                try:
                    h = old_h - (old_h - new_h) * ease(p)
                    if top_fixed:
                        self.set_clip(0, h)
                    else:
                        self.set_clip(old_h - h, old_h)
                except Exception:
                    log("morph error: " + traceback.format_exc())
                    p = 1.0
                if p < 1.0:
                    self.root.after(10, up)
                else:
                    finish()
            t0[0] = time.time()
            up()
            return

        # roll down: show the new layout clipped to the old size, then open it up
        try:
            # clip first (predicted offset), so the full new frame is never shown unclipped
            off = 0 if top_fixed else max(0, new_h - old_h)
            self.set_clip(off, off + old_h)
            self.draw()
            off = old_top - (self.anchor[1] - self.ph)    # actual old top inside the new window
            off = min(max(off, 0), max(0, self.ph - old_h))
            self.set_clip(off, off + old_h)
        except Exception:
            log("morph error: " + traceback.format_exc())
            finish()
            return
        total = self.ph
        self.draw_hold = True     # no heavy redraws (EQ panel) between animation frames

        def down():
            p = prog()
            try:
                k = ease(p)
                self.set_clip(off * (1 - k), off + old_h + (total - off - old_h) * k)
            except Exception:
                log("morph error: " + traceback.format_exc())
                p = 1.0
            if p < 1.0:
                self.root.after(10, down)
            else:
                finish(redraw=False)   # already showing the final layout
        t0[0] = time.time()       # start the clock after the (slow) first render
        down()

    def open_editor(self):
        """Toggle the glass EQ panel above the bar."""
        def toggle():
            if self.eqp is not None:
                self.eqp.cancel()
                self.eqp = None
            else:
                try:
                    self.eqp = EQPanel(self.eq)
                except Exception:
                    log("EQ panel error: " + traceback.format_exc())
        self.morph(toggle)

    def eq_save_new(self):
        from tkinter import simpledialog
        self.asking = True   # keep the panel open while the name dialog is up
        try:
            name = simpledialog.askstring("Lưu EQ mới", "Tên profile:", parent=self.root,
                                          initialvalue=self.eqp.label + " 2")
        except Exception:
            name = None
        finally:
            self.asking = False
            self.last_active = time.time()
        if name and name.strip() and self.eqp is not None:
            self.eqp.save_new(name.strip())

    def on_wheel(self, e):
        eh = self.eq_hit(e)
        if eh is not None:
            if eh[0] and eh[0][0] in ("slider", "freq", "q"):
                self.eqp.wheel(eh[0][0], eh[0][1], e.delta > 0)
                self.draw()
            return
        self.vol_val = max(0.0, min(1.0, self.vol_val + (0.04 if e.delta > 0 else -0.04)))
        self.vol.set(self.vol_val)
        self.draw()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    # native crashes (access violation in a ctypes/COM call) kill pythonw silently: dump the
    # Python stack of every thread to this file so the next one can be traced
    try:
        import faulthandler
        _crash_file = open(os.path.join(HERE, "glass-media-bar.crash.txt"), "a", encoding="utf-8")
        _crash_file.write(f"\n--- start {datetime.now():%Y-%m-%d %H:%M:%S} pid {os.getpid()}\n")
        _crash_file.flush()
        faulthandler.enable(_crash_file, all_threads=True)
    except Exception:
        pass
    App().run()
