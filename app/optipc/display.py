"""Fréquence de l'écran principal, sans droits administrateur."""
import ctypes

ENUM_CURRENT = -1
CDS_UPDATEREGISTRY = 0x1
CDS_TEST = 0x2
DM_DISPLAYFREQUENCY = 0x400000
INTERLACED = 0x2


class _DevMode(ctypes.Structure):
    _fields_ = [
        ('dmDeviceName', ctypes.c_wchar * 32),
        ('dmSpecVersion', ctypes.c_ushort),
        ('dmDriverVersion', ctypes.c_ushort),
        ('dmSize', ctypes.c_ushort),
        ('dmDriverExtra', ctypes.c_ushort),
        ('dmFields', ctypes.c_ulong),
        ('dmPositionX', ctypes.c_long),
        ('dmPositionY', ctypes.c_long),
        ('dmDisplayOrientation', ctypes.c_ulong),
        ('dmDisplayFixedOutput', ctypes.c_ulong),
        ('dmColor', ctypes.c_short),
        ('dmDuplex', ctypes.c_short),
        ('dmYResolution', ctypes.c_short),
        ('dmTTOption', ctypes.c_short),
        ('dmCollate', ctypes.c_short),
        ('dmFormName', ctypes.c_wchar * 32),
        ('dmLogPixels', ctypes.c_ushort),
        ('dmBitsPerPel', ctypes.c_ulong),
        ('dmPelsWidth', ctypes.c_ulong),
        ('dmPelsHeight', ctypes.c_ulong),
        ('dmDisplayFlags', ctypes.c_ulong),
        ('dmDisplayFrequency', ctypes.c_ulong),
        ('dmICMMethod', ctypes.c_ulong),
        ('dmICMIntent', ctypes.c_ulong),
        ('dmMediaType', ctypes.c_ulong),
        ('dmDitherType', ctypes.c_ulong),
        ('dmReserved1', ctypes.c_ulong),
        ('dmReserved2', ctypes.c_ulong),
        ('dmPanningWidth', ctypes.c_ulong),
        ('dmPanningHeight', ctypes.c_ulong),
    ]


def _read(index):
    mode = _DevMode()
    mode.dmSize = ctypes.sizeof(_DevMode)
    ok = ctypes.windll.user32.EnumDisplaySettingsW(None, ctypes.c_ulong(index & 0xFFFFFFFF), ctypes.byref(mode))
    return mode if ok else None


def choices(rates, current):
    """59 et 60 Hz désignent le même mode : seul le chiffre rond est gardé."""
    rates = {r for r in rates if r > 1} | {current}
    return sorted(r for r in rates if r == current or not (r + 1 in rates and (r + 1) % 5 in (0, 4)))


def info():
    try:
        now = _read(ENUM_CURRENT)
        if not now or now.dmDisplayFrequency <= 1:
            return None
        rates = set()
        index = 0
        while index < 2000:
            mode = _read(index)
            if not mode:
                break
            index += 1
            same = (mode.dmPelsWidth, mode.dmPelsHeight, mode.dmBitsPerPel) == (now.dmPelsWidth, now.dmPelsHeight, now.dmBitsPerPel)
            if same and not mode.dmDisplayFlags & INTERLACED:
                rates.add(int(mode.dmDisplayFrequency))
        current = int(now.dmDisplayFrequency)
        return {'current': current, 'rates': choices(rates, current)}
    except (AttributeError, OSError):
        return None


def set_rate(hz):
    """Applique une fréquence annoncée par l'écran, après un essai à blanc."""
    known = info()
    if not known or hz not in known['rates']:
        return {'ok': False, 'message': "Cet écran ne propose pas cette fréquence.", 'display': known}
    mode = _read(ENUM_CURRENT)
    mode.dmDisplayFrequency = hz
    mode.dmFields = DM_DISPLAYFREQUENCY
    change = ctypes.windll.user32.ChangeDisplaySettingsExW
    ok = change(None, ctypes.byref(mode), None, CDS_TEST, None) == 0 and change(None, ctypes.byref(mode), None, CDS_UPDATEREGISTRY, None) == 0
    result = {'ok': ok, 'display': info()}
    if not ok:
        result['message'] = "Windows a refusé cette fréquence."
    return result
