"""Moondrop DAWN PRO 2 hardware-EQ slot control over HID (Windows, ctypes only, no extra packages).

Protocol read from Moondrop's own web tuner (hub.moondroplab.tech, class for "DAWN PRO2"):
  HID output report id 75, payload [OP, CMD, LEN, data...]
  read active EQ slot : [0x80, 15, 0]     -> reply byte[3] = slot
  set  active EQ slot : [0x01, 15, 1, n]  (slot 7 = custom PEQ)
  save to flash       : [0x01, 1, 0]      (not used here: switching only, nothing persisted)

Usage:  python dawn_eq.py            -> print active slot
        python dawn_eq.py set <n>    -> switch slot
"""
import ctypes
import sys
import time
from ctypes import wintypes

VID, PID = 0x35D8, 0x011D
REPORT_ID = 75
OP_READ, OP_WRITE, EQ_ACTIVE, EQ_UPDATE, EQ_COEFF = 0x80, 0x01, 15, 9, 10

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
hid = ctypes.WinDLL("hid")
sapi = ctypes.WinDLL("setupapi", use_last_error=True)


class GUID(ctypes.Structure):
    _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("guid", GUID), ("flags", wintypes.DWORD),
                ("reserved", ctypes.c_void_p)]


class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Size", wintypes.ULONG), ("VendorID", wintypes.USHORT),
                ("ProductID", wintypes.USHORT), ("Version", wintypes.USHORT)]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [("Usage", wintypes.USHORT), ("UsagePage", wintypes.USHORT),
                ("InputReportByteLength", wintypes.USHORT), ("OutputReportByteLength", wintypes.USHORT),
                ("FeatureReportByteLength", wintypes.USHORT), ("Reserved", wintypes.USHORT * 17),
                ("rest", wintypes.USHORT * 10)]


class OVERLAPPED(ctypes.Structure):
    _fields_ = [("Internal", ctypes.c_void_p), ("InternalHigh", ctypes.c_void_p),
                ("Offset", wintypes.DWORD), ("OffsetHigh", wintypes.DWORD), ("hEvent", wintypes.HANDLE)]


k32.CreateFileW.restype = wintypes.HANDLE
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
k32.CreateEventW.restype = wintypes.HANDLE
sapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
sapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
sapi.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(GUID),
                                             wintypes.DWORD, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA)]
sapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
                                                  ctypes.c_void_p, wintypes.DWORD,
                                                  ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
sapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
INVALID = wintypes.HANDLE(-1).value


def hid_paths():
    g = GUID()
    hid.HidD_GetHidGuid(ctypes.byref(g))
    info = sapi.SetupDiGetClassDevsW(ctypes.byref(g), None, None, 0x12)  # PRESENT | DEVICEINTERFACE
    out = []
    i = 0
    while True:
        d = SP_DEVICE_INTERFACE_DATA()
        d.cbSize = ctypes.sizeof(d)
        if not sapi.SetupDiEnumDeviceInterfaces(info, None, ctypes.byref(g), i, ctypes.byref(d)):
            break
        i += 1
        need = wintypes.DWORD()
        sapi.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(d), None, 0, ctypes.byref(need), None)
        buf = ctypes.create_string_buffer(need.value)
        ctypes.memmove(buf, ctypes.byref(wintypes.DWORD(8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6)), 4)
        if sapi.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(d), buf, need, None, None):
            out.append(ctypes.wstring_at(ctypes.addressof(buf) + 4))
    sapi.SetupDiDestroyDeviceInfoList(info)
    return [p for p in out if f"vid_{VID:04x}&pid_{PID:04x}" in p.lower()]


# ---------------------------------------------------------------- biquad coefficients
# Port of the web tuner's nj()/rj()/sj()/oj()/ij()/aj()/lj(): RBJ biquads at 96 kHz,
# packed as 5 x int32 Q30 little-endian: b0, b1, b2, -a1, -a2.
import math
import struct

FS = 96000
TYPES = {"DISABLED": 0, "LOW_SHELF": 1, "PEAKING": 2, "HIGH_SHELF": 3, "LOW_PASS": 4, "HIGH_PASS": 5}


def _biquad(f, gain, q, t):
    w = f * math.pi * 2 / FS
    c, s = math.cos(w), math.sin(w)
    if t == 2:  # peaking
        A = math.sqrt(10 ** (gain / 20))
        al = s / (2 * q)
        l = al / A + 1
        a = [1, c * -2 / l, (1 - al / A) / l]
        b = [(al * A + 1) / l, c * -2 / l, (1 - al * A) / l]
    elif t in (1, 3):  # low / high shelf
        A = 10 ** (gain / 40)
        al = s / 2 * math.sqrt((A + 1 / A) * (1 / q - 1) + 2)
        sa = 2 * math.sqrt(A) * al
        if t == 1:
            l = A + 1 + (A - 1) * c + sa
            a = [1, -2 * (A - 1 + (A + 1) * c) / l, (A + 1 + (A - 1) * c - sa) / l]
            b = [A * (A + 1 - (A - 1) * c + sa) / l, 2 * A * (A - 1 - (A + 1) * c) / l,
                 A * (A + 1 - (A - 1) * c - sa) / l]
        else:
            l = A + 1 - (A - 1) * c + sa
            a = [1, 2 * (A - 1 - (A + 1) * c) / l, (A + 1 - (A - 1) * c - sa) / l]
            b = [A * (A + 1 + (A - 1) * c + sa) / l, -2 * A * (A - 1 + (A + 1) * c) / l,
                 A * (A + 1 + (A - 1) * c - sa) / l]
    elif t in (4, 5):  # low / high pass
        al = s / (2 * q)
        i = al + 1
        a = [1, c * -2 / i, (1 - al) / i]
        if t == 4:
            b = [(1 - c) / 2 / i, (1 - c) / i, (1 - c) / 2 / i]
        else:
            b = [(1 + c) / 2 / i, (-1 - c) / i, (1 + c) / 2 / i]
    else:
        return None
    return b, a


def _biquad_bytes(f, gain, q, t):
    ba = _biquad(f, gain, q, t)
    if ba is None:
        return bytes(20)
    b, a = ba
    qa = [round(x * 1073741824) for x in a]
    qb = [round(x * 1073741824) for x in b]
    vals = [qb[0], qb[1], qb[2], -qa[1], -qa[2]]
    return b"".join(struct.pack("<I", v & 0xFFFFFFFF) for v in vals)


def coeffs(freq, gain, q, ftype):
    return _biquad_bytes(freq, gain, q, ftype)


def response_db(bands, freqs, preamp=0.0):
    """Total magnitude (dB) of the band chain at each frequency (for the editor graph)."""
    import cmath
    out = []
    parts = [_biquad(b["freq"], b["gain"], b["q"], b.get("type", 2)) for b in bands if b.get("on", True)]
    parts = [p for p in parts if p]
    for f in freqs:
        z1 = cmath.exp(-1j * 2 * math.pi * f / FS)
        z2 = z1 * z1
        h = 1.0
        for b, a in parts:
            h *= (b[0] + b[1] * z1 + b[2] * z2) / (a[0] + a[1] * z1 + a[2] * z2)
        out.append(20 * math.log10(max(abs(h), 1e-9)) + preamp)
    return out


def format_profile(name, preamp, bands):
    names = {1: "LSC", 2: "PK", 3: "HSC", 4: "LP", 5: "HP"}
    lines = [f"# name: {name}", f"Preamp: {preamp:.1f} dB"]
    for i, b in enumerate(bands, 1):
        lines.append(f"Filter {i}: {'ON' if b.get('on', True) else 'OFF'} {names.get(b.get('type', 2), 'PK')} "
                     f"Fc {int(b['freq'])} Hz Gain {b['gain']:.1f} dB Q {b['q']:.3f}")
    return "\n".join(lines) + "\n"


_TYPE_BY_NAME = {"PK": 2, "PEQ": 2, "LS": 1, "LSC": 1, "HS": 3, "HSC": 3, "LP": 4, "LPQ": 4,
                 "HP": 5, "HPQ": 5}


def parse_profile(path):
    """APO/AutoEQ text -> (preamp_db, [8 band dicts]); missing bands padded as 0 dB peaking."""
    import re
    pre, bands = 0.0, []
    for line in open(path, encoding="utf-8-sig"):
        m = re.match(r"\s*Preamp:\s*(-?[\d.]+)", line, re.I)
        if m:
            pre = float(m.group(1))
            continue
        m = re.match(r"\s*Filter\s*\d*:\s*(ON|OFF)\s+(\w+)\s+Fc\s+([\d.]+)\s*Hz"
                     r"(?:\s+Gain\s+(-?[\d.]+)\s*dB)?(?:\s+Q\s+([\d.]+))?", line, re.I)
        if m and len(bands) < 8:
            t = _TYPE_BY_NAME.get(m.group(2).upper(), 2)
            bands.append(dict(freq=int(float(m.group(3))), gain=float(m.group(4) or 0),
                              q=float(m.group(5) or 0.707), type=t, on=m.group(1).upper() == "ON"))
    while len(bands) < 8:
        bands.append(dict(freq=1000, gain=0.0, q=1.0, type=2, on=True))
    return pre, bands


class Dawn:
    def __init__(self):
        self.h = None
        for p in hid_paths():
            h = k32.CreateFileW(p, 0xC0000000, 3, None, 3, 0x40000000, None)  # R/W, share, OPEN, OVERLAPPED
            if h in (None, INVALID):
                continue
            caps = HIDP_CAPS()
            pp = ctypes.c_void_p()
            ok = hid.HidD_GetPreparsedData(h, ctypes.byref(pp)) and hid.HidP_GetCaps(pp, ctypes.byref(caps)) == 0x110000
            if pp:
                hid.HidD_FreePreparsedData(pp)
            if ok and caps.OutputReportByteLength > 0 and caps.InputReportByteLength > 0:
                self.h, self.out_len, self.in_len, self.path = h, caps.OutputReportByteLength, caps.InputReportByteLength, p
                return
            k32.CloseHandle(h)
        raise OSError("DAWN PRO 2 HID interface not found")

    def close(self):
        if self.h:
            k32.CloseHandle(self.h)
            self.h = None

    def _io(self, fn, buf, n, timeout_ms):
        ov = OVERLAPPED()
        ov.hEvent = k32.CreateEventW(None, True, False, None)
        try:
            done = wintypes.DWORD()
            if not fn(self.h, buf, n, None, ctypes.byref(ov)):
                if ctypes.get_last_error() != 997:  # ERROR_IO_PENDING
                    raise OSError(f"HID io error {ctypes.get_last_error()}")
                if k32.WaitForSingleObject(ov.hEvent, timeout_ms) != 0:
                    k32.CancelIo(self.h)
                    raise TimeoutError("no reply from DAC")
            k32.GetOverlappedResult(self.h, ctypes.byref(ov), ctypes.byref(done), False)
            return done.value
        finally:
            k32.CloseHandle(ov.hEvent)

    def send(self, payload):
        buf = (ctypes.c_ubyte * self.out_len)()
        buf[0] = REPORT_ID
        for i, b in enumerate(payload[: self.out_len - 1]):
            buf[i + 1] = b
        self._io(k32.WriteFile, buf, self.out_len, 1000)

    def query(self, payload, timeout_ms=1500):
        self.send(payload)
        end = time.time() + timeout_ms / 1000
        while time.time() < end:
            buf = (ctypes.c_ubyte * self.in_len)()
            self._io(k32.ReadFile, buf, self.in_len, int((end - time.time()) * 1000) + 1)
            data = bytes(buf)
            # reply echoes the command byte; skip unrelated input reports (volume keys etc.)
            if data[0] == REPORT_ID and len(data) > 2 and data[2] == payload[1]:
                return data[1:]
        raise TimeoutError("no matching reply")

    def get_slot(self):
        return self.query([OP_READ, EQ_ACTIVE, 0])[3]

    def read_band(self, band):
        """-> dict(freq, gain, q, type, coeffs) of PEQ band 0..7 (raw reply kept for checks)."""
        r = self.query([OP_READ, EQ_UPDATE, 2, 0, band])
        f, qr, gr = struct.unpack_from("<Hhh", r, 27)
        return dict(freq=f, q=qr / 256, gain=gr / 256, type=r[33], coeffs=bytes(r[7:27]))

    def read_bands(self):
        out = []
        for b in range(8):
            out.append(self.read_band(b))
            time.sleep(0.05)
        return out

    def write_band(self, band, freq, gain, q, ftype):
        """Same packet as the web tuner's writeSinglePEQ (33-byte payload)."""
        gain = round(max(-20.0, min(20.0, float(gain))), 1)
        q = round(max(0.1, min(20.0, float(q))), 1)
        freq = int(max(20, min(20000, freq)))
        p = bytearray(33)
        p[0], p[1] = 0, band                       # bank index 0, band
        p[4:24] = coeffs(freq, gain, q, ftype)
        struct.pack_into("<Hhh", p, 24, freq, round(q * 256), round(gain * 256))
        p[30] = ftype
        p[32] = 7                                  # peqIndex of DAWN PRO 2
        self.send([OP_WRITE, EQ_UPDATE, 33] + list(p))
        time.sleep(0.03)

    def enable_all(self):
        self.send([OP_WRITE, EQ_COEFF, 4, 0, 0, 255, 255])
        time.sleep(0.06)

    def write_bands(self, bands):
        """bands: list of 8 dicts freq/gain/q/type[/on]. RAM only (no flash save): replug restores.
        A band that is off is written as 0 dB peaking (no effect)."""
        for i, b in enumerate(bands[:8]):
            if b.get("on", True):
                self.write_band(i, b["freq"], b["gain"], b["q"], b.get("type", 2))
            else:
                self.write_band(i, b["freq"], 0.0, 1.0, 2)
        self.enable_all()

    def write_pregain(self, db):
        """Web tuner's writePreGain (CMD 35, int16 dB*256). RAM only."""
        v = max(-32768, min(32767, round(max(-20.0, min(0.0, float(db))) * 256)))
        self.send([OP_WRITE, 35, 2] + list(struct.pack("<h", v)))
        time.sleep(0.06)

    def read_pregain(self):
        r = self.query([OP_READ, 35, 0])
        return struct.unpack_from("<h", r, 3)[0] / 256

    def set_slot(self, n):
        self.send([OP_WRITE, EQ_ACTIVE, 1, int(n)])


if __name__ == "__main__":
    d = Dawn()
    try:
        print("path:", d.path, "out", d.out_len, "in", d.in_len)
        if len(sys.argv) >= 3 and sys.argv[1] == "set":
            d.set_slot(int(sys.argv[2]))
            time.sleep(0.2)
        elif len(sys.argv) >= 2 and sys.argv[1] == "flat":
            d.write_bands([dict(freq=1000, gain=0.0, q=1.0, type=2)] * 8)
            print("wrote flat EQ (RAM only)")
        elif len(sys.argv) >= 3 and sys.argv[1] == "load":
            pre, bands = parse_profile(sys.argv[2])
            d.write_bands(bands)
            print("loaded", sys.argv[2], "(RAM only; preamp in file:", pre, "dB, not changed)")
        b0 = d.read_band(0)
        print("band1 now:", b0["freq"], "Hz", round(b0["gain"], 1), "dB")
        print("active EQ slot:", d.get_slot())
    finally:
        d.close()
