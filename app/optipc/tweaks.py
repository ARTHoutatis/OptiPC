"""Réglages utilisateur (HKCU) appliqués sans droits administrateur, directement dans le registre."""
import ctypes
import time

try:
    import winreg
except ImportError:  # tests hors Windows
    winreg = None

STORAGE_SENSE_KEY = r'HKCU\Software\Microsoft\Windows\CurrentVersion\StorageSense\Parameters\StoragePolicy'
BG_KEY = r'HKCU\Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications'
ADV_KEY = r'HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced'
DESK_KEY = r'HKCU\Control Panel\Desktop'
PERS_KEY = r'HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize'
ADS_KEY = r'HKCU\Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo'
CDM_KEY = r'HKCU\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager'

ADS_VALUES = [
    'SubscribedContent-338388Enabled',
    'SubscribedContent-338389Enabled',
    'SubscribedContent-338393Enabled',
    'SubscribedContent-353694Enabled',
    'SubscribedContent-353696Enabled',
    'SoftLandingEnabled',
    'SystemPaneSuggestionsEnabled',
]


def _op(key, name, type_=None, value=None, delete=False):
    return {'key': key, 'name': name, 'type': type_, 'value': value, 'del': delete}


GAME_KEY = r'HKCU\Software\Microsoft\Windows\CurrentVersion\GameDVR'
PUSH_KEY = r'HKCU\Software\Microsoft\Windows\CurrentVersion\PushNotifications'
APPROVED_KEY = r'HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved'

USER_OPS = {
    'gamerec': {
        'on': [_op(GAME_KEY, 'HistoricalCaptureEnabled', 'REG_DWORD', '0')],
        'off': [_op(GAME_KEY, 'HistoricalCaptureEnabled', 'REG_DWORD', '1')],
    },
    # Même valeur que l'interrupteur « Notifications » des Paramètres de Windows.
    'notifications': {
        'on': [_op(PUSH_KEY, 'ToastEnabled', 'REG_DWORD', '0')],
        'off': [_op(PUSH_KEY, 'ToastEnabled', 'REG_DWORD', '1')],
    },
    'background': {
        'on': [_op(BG_KEY, 'GlobalUserDisabled', 'REG_DWORD', '1')],
        'off': [_op(BG_KEY, 'GlobalUserDisabled', delete=True)],
    },
    'copilot': {
        'on': [_op(ADV_KEY, 'ShowCopilotButton', 'REG_DWORD', '0')],
        'off': [_op(ADV_KEY, 'ShowCopilotButton', delete=True)],
    },
    'menudelay': {
        'on': [_op(DESK_KEY, 'MenuShowDelay', 'REG_SZ', '200')],
        'off': [_op(DESK_KEY, 'MenuShowDelay', 'REG_SZ', '400')],
    },
    'transparency': {
        'on': [_op(PERS_KEY, 'EnableTransparency', 'REG_DWORD', '0')],
        'off': [_op(PERS_KEY, 'EnableTransparency', 'REG_DWORD', '1')],
    },
    'ads': {
        'on': [_op(ADS_KEY, 'Enabled', 'REG_DWORD', '0')]
        + [_op(CDM_KEY, name, 'REG_DWORD', '0') for name in ADS_VALUES],
        'off': [_op(ADS_KEY, 'Enabled', delete=True)]
        + [_op(CDM_KEY, name, delete=True) for name in ADS_VALUES],
    },
}

REG_ERROR = 'Windows a refusé la modification du registre.'


def _apply_op(op):
    root, _, path = op['key'].partition('\\')
    if root != 'HKCU':
        return {'ok': False, 'error': REG_ERROR}
    try:
        if op['del']:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, op['name'])
            except FileNotFoundError:
                pass
            return {'ok': True}
        kind = getattr(winreg, op['type'] or 'REG_DWORD')
        value = op['value'] if op['value'] is not None else ''
        if kind == winreg.REG_DWORD:
            value = int(value)
        elif kind == winreg.REG_BINARY:
            value = bytes.fromhex(value)
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, op['name'], 0, kind, value)
        return {'ok': True}
    except OSError:
        return {'ok': False, 'error': REG_ERROR}


FX_KEY = r'HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects'
METRICS_KEY = r'HKCU\Control Panel\Desktop\WindowMetrics'
DWM_KEY = r'HKCU\Software\Microsoft\Windows\DWM'
# Menus, listes, défilement, fondus, info-bulles, ombres et animations (voir scan.ps1).
FX_MASK = 0x0000000200042C0E
FX_DEFAULT = bytes([0x9E, 0x3E, 0x07, 0x80, 0x12, 0x00, 0x00, 0x00])
# clé, nom, type, valeur sans animations, valeur normale
FX_VALUES = [
    (FX_KEY, 'VisualFXSetting', 'REG_DWORD', '3', '0'),
    (DESK_KEY, 'DragFullWindows', 'REG_SZ', '0', '1'),
    (DESK_KEY, 'FontSmoothing', 'REG_SZ', '2', '2'),
    (DESK_KEY, 'ListviewAlphaSelect', 'REG_SZ', '0', '1'),
    (METRICS_KEY, 'MinAnimate', 'REG_SZ', '0', '1'),
    (ADV_KEY, 'TaskbarAnimations', 'REG_DWORD', '0', '1'),
    (ADV_KEY, 'IconsOnly', 'REG_DWORD', '0', '0'),
    (ADV_KEY, 'ListviewAlphaSelect', 'REG_DWORD', '0', '1'),
    (ADV_KEY, 'DisablePreviewDesktop', 'REG_DWORD', '1', '0'),
    (DWM_KEY, 'EnableAeroPeek', 'REG_DWORD', '0', '1'),
    (DWM_KEY, 'AlwaysHibernateThumbnails', 'REG_DWORD', '0', '1'),
]


def _read_mask():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, DESK_KEY.partition('\\')[2]) as key:
            value = winreg.QueryValueEx(key, 'UserPreferencesMask')[0]
        return value if isinstance(value, bytes) and len(value) >= 5 else FX_DEFAULT
    except OSError:
        return FX_DEFAULT


def _broadcast_settings():
    """Prévient les fenêtres ouvertes que les réglages d'affichage ont changé."""
    try:
        result = ctypes.c_size_t()
        ctypes.windll.user32.SendMessageTimeoutW(ctypes.c_void_p(0xFFFF), 0x1A, ctypes.c_size_t(0), None, 2, 1000, ctypes.byref(result))
    except (OSError, AttributeError):
        pass


def _apply_visual_fx(on):
    raw = _read_mask()
    mask = int.from_bytes(raw[:8], 'little')
    mask = mask & ~FX_MASK if on else mask | FX_MASK
    ops = [_op(DESK_KEY, 'UserPreferencesMask', 'REG_BINARY', (mask.to_bytes(8, 'little')[: len(raw[:8])] + raw[8:]).hex())]
    ops += [_op(key, name, kind, reduced if on else normal) for key, name, kind, reduced, normal in FX_VALUES]
    for op in ops:
        result = _apply_op(op)
        if not result['ok']:
            return result
    _broadcast_settings()
    return {'ok': True}


def _restart_notifications():
    """Windows relit ce réglage quand son service de notifications redémarre. Faux s'il refuse."""
    names = []
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Services') as services:
        for i in range(winreg.QueryInfoKey(services)[0]):
            name = winreg.EnumKey(services, i)
            if name.lower().startswith('wpnuserservice_'):
                names.append(name)
    api = ctypes.WinDLL('advapi32')
    for fn in (api.OpenSCManagerW, api.OpenServiceW):
        fn.restype = ctypes.c_void_p
    manager = api.OpenSCManagerW(None, None, 1)
    done = False
    for name in names if manager else []:
        service = api.OpenServiceW(ctypes.c_void_p(manager), ctypes.c_wchar_p(name), 0x4 | 0x10 | 0x20)  # état, démarrer, arrêter
        if not service:
            continue
        status = (ctypes.c_ulong * 7)()
        if api.ControlService(ctypes.c_void_p(service), 1, status):
            for _ in range(50):
                api.QueryServiceStatus(ctypes.c_void_p(service), status)
                if status[1] == 1:
                    break
                time.sleep(0.1)
            done = bool(api.StartServiceW(ctypes.c_void_p(service), 0, None)) or done
        api.CloseServiceHandle(ctypes.c_void_p(service))
    if manager:
        api.CloseServiceHandle(ctypes.c_void_p(manager))
    return done


def run_user_tweak_part(tweak_id, on):
    if tweak_id == 'visualfx':
        return _apply_visual_fx(on)
    ops = USER_OPS.get(tweak_id)
    if not ops:
        return {'ok': True}
    for op in ops['on' if on else 'off']:
        result = _apply_op(op)
        if not result['ok']:
            return result
    if tweak_id == 'notifications':
        try:
            return {'ok': True, 'reboot': not _restart_notifications()}
        except (OSError, AttributeError):
            return {'ok': True, 'reboot': True}
    return {'ok': True}


def set_storage_sense_value(enabled):
    result = _apply_op(
        {
            'key': STORAGE_SENSE_KEY,
            'name': '01',
            'type': 'REG_DWORD',
            'value': '1' if enabled else '0',
            'del': False,
        }
    )
    return result['ok']


def set_user_startup_app(scope, name, enabled):
    """Même mécanisme que le Gestionnaire des tâches : l'appli reste installée."""
    key = APPROVED_KEY + ('\\Run' if scope == 'user' else '\\StartupFolder')
    return _apply_op(_op(key, name, 'REG_BINARY', ('02' if enabled else '03') + '00' * 11))
