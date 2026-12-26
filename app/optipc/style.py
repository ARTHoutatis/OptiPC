"""Style Windows XP : barre RetroBar, fond, icônes, raccourcis, ombres, couleurs, et OptiPC elle-même.

Chaque partie s'active et s'annule séparément. L'état d'avant est noté dans style.json
pour pouvoir le remettre. Les parties « raccourcis » et « lancement de RetroBar »
demandent l'accord de Windows et passent par admin-helper.ps1.
"""
import ctypes
import glob
import json
import os
import shutil
import struct
import subprocess
import time

try:
    import winreg
except ImportError:  # tests hors Windows
    winreg = None

from . import shortcuts
from .ps import _run

PARTS = ['retrobar', 'wallpaper', 'icons', 'arrows', 'shadows', 'colors', 'app']
AUTOSTART = 3  # version du lancement au démarrage
RETROBAR_THEME = 'Windows XP Blue'
RETROBAR_URL = 'https://github.com/dremin/RetroBar/releases/latest'

EXPLORER = r'Software\Microsoft\Windows\CurrentVersion\Explorer'
ADVANCED = EXPLORER + r'\Advanced'
ACCENT = EXPLORER + r'\Accent'
DESKTOP = r'Control Panel\Desktop'
PERSONALIZE = r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize'
DWM = r'Software\Microsoft\Windows\DWM'
RUN = r'Software\Microsoft\Windows\CurrentVersion\Run'
SHOWN = EXPLORER + r'\HideDesktopIcons\NewStartPanel'
STUCK_RECTS = EXPLORER + r'\StuckRects3'
SHELL_ICONS = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Shell Icons'

CLSID_PC = '{20D04FE0-3AEA-1069-A2D8-08002B30309D}'
CLSID_DOCS = '{59031a47-3f72-44a7-89c5-5595fe6b30ee}'
CLSID_NET = '{F02C1A0D-BE21-4350-88B0-7367FC96EF3C}'
CLSID_BIN = '{645FF040-5081-101B-9F08-00AA002F954E}'


def _icon_key(clsid):
    return EXPLORER + '\\CLSID\\' + clsid + r'\DefaultIcon'


# nom de l'icône -> (clé, valeurs du registre, icône normale de Windows)
ICONS = {
    'pc': (_icon_key(CLSID_PC), [''], r'%SystemRoot%\System32\imageres.dll,-109'),
    'documents': (_icon_key(CLSID_DOCS), [''], r'%SystemRoot%\System32\imageres.dll,-123'),
    'network': (_icon_key(CLSID_NET), [''], r'%SystemRoot%\System32\imageres.dll,-25'),
    'bin-empty': (_icon_key(CLSID_BIN), ['empty', ''], r'%SystemRoot%\System32\imageres.dll,-55'),
    'bin-full': (_icon_key(CLSID_BIN), ['full'], r'%SystemRoot%\System32\imageres.dll,-54'),
}
DEFAULT_WALLPAPER = r'%SystemRoot%\Web\Wallpaper\Windows\img0.jpg'
XP_BLUE = (0, 84, 227)
WINDOWS_BLUE = (0, 120, 212)

_app_dir = None
_data_dir = None


def configure(app_dir, user_data_dir):
    global _app_dir, _data_dir
    _app_dir = app_dir
    _data_dir = user_data_dir


# --- Registre et mémoire des réglages d'avant ------------------------------------

def _get(key, name, root=None):
    try:
        with winreg.OpenKey(root or winreg.HKEY_CURRENT_USER, key) as k:
            value, kind = winreg.QueryValueEx(k, name)
        return {'value': value.hex() if isinstance(value, bytes) else value, 'kind': kind}
    except OSError:
        return None


def _value(key, name, root=None):
    found = _get(key, name, root)
    return found['value'] if found else None


def _set(key, name, value, kind):
    if kind == winreg.REG_BINARY and isinstance(value, str):
        value = bytes.fromhex(value)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, kind, value)


def _delete(key, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)
    except OSError:
        pass


def _memory_path():
    return os.path.join(_data_dir, 'style.json')


def _load():
    try:
        with open(_memory_path(), 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data):
    os.makedirs(_data_dir, exist_ok=True)
    tmp = _memory_path() + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _memory_path())


def _apply(data, part, values):
    """Écrit les valeurs d'une partie en notant d'abord ce qu'il y avait avant."""
    before = data.setdefault('before', {})
    if part not in before:
        before[part] = [{'key': key, 'name': name, 'was': _get(key, name)} for key, name, _v, _k in values]
        _save(data)
    for key, name, value, kind in values:
        _set(key, name, value, kind)


def _restore(data, part, defaults):
    """Remet l'état d'avant, ou celui de Windows si le style avait été fait sans OptiPC."""
    before = data.get('before', {}).pop(part, None)
    if before is None:
        for key, name, value, kind in defaults:
            if value is None:
                _delete(key, name)
            else:
                _set(key, name, value, kind)
    else:
        for item in before:
            if item['was'] is None:
                _delete(item['key'], item['name'])
            else:
                _set(item['key'], item['name'], item['was']['value'], item['was']['kind'])
    _save(data)


def _same_path(a, b):
    norm = lambda p: os.path.normcase(os.path.normpath(os.path.expandvars(p.split(',')[0] if p.lower().endswith(',0') else p)))
    return bool(a) and bool(b) and norm(a) == norm(b)


# --- RetroBar -------------------------------------------------------------------------

def _retrobar_exe():
    local = os.environ.get('LOCALAPPDATA') or ''
    places = [
        os.path.join(local, 'Programs', 'RetroBar', 'RetroBar.exe'),
        os.path.join(os.environ.get('ProgramFiles') or '', 'RetroBar', 'RetroBar.exe'),
    ] + glob.glob(os.path.join(local, 'Microsoft', 'WinGet', 'Packages', 'dremin.RetroBar_*', '**', 'RetroBar.exe'), recursive=True)
    return next((p for p in places if os.path.isfile(p)), None)


def _retrobar_running():
    code, out, _err, _t = _run(['tasklist.exe', '/FI', 'IMAGENAME eq RetroBar.exe', '/FO', 'CSV', '/NH'], 15000)
    return code == 0 and 'retrobar.exe' in out.lower()


def _retrobar_settings_path():
    return os.path.join(os.environ.get('LOCALAPPDATA') or '', 'RetroBar', 'settings.json')


def _retrobar_settings():
    try:
        with open(_retrobar_settings_path(), 'r', encoding='utf-8-sig') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write_retrobar_settings(settings):
    path = _retrobar_settings_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)


def _install_retrobar():
    winget = shutil.which('winget')
    if not winget:
        return None
    _run([winget, 'install', '--id', 'dremin.RetroBar', '-e', '--source', 'winget', '--silent', '--disable-interactivity',
          '--accept-package-agreements', '--accept-source-agreements'], 10 * 60 * 1000)
    return _retrobar_exe()


def _stop_retrobar():
    if not _retrobar_running():
        return
    # Fermeture normale d'abord : RetroBar remet alors lui-même la barre de Windows.
    _run(['taskkill.exe', '/IM', 'RetroBar.exe'], 10000)
    for _ in range(12):
        time.sleep(0.25)
        if not _retrobar_running():
            break
    else:
        _run(['taskkill.exe', '/F', '/IM', 'RetroBar.exe'], 10000)
        time.sleep(0.5)


def _windows_taskbar(state=None):
    """Lit (ou règle) la barre de Windows : 1 = masquée automatiquement, 2 = toujours visible."""
    user32 = ctypes.windll.user32

    class AppBarData(ctypes.Structure):
        _fields_ = [('cbSize', ctypes.c_ulong), ('hWnd', ctypes.c_void_p), ('uCallbackMessage', ctypes.c_uint), ('uEdge', ctypes.c_uint),
                    ('left', ctypes.c_long), ('top', ctypes.c_long), ('right', ctypes.c_long), ('bottom', ctypes.c_long), ('lParam', ctypes.c_ssize_t)]

    bar = AppBarData()
    bar.cbSize = ctypes.sizeof(AppBarData)
    if state is None:
        return ctypes.windll.shell32.SHAppBarMessage(4, ctypes.byref(bar)) & 1 or 2
    user32.FindWindowW.restype = ctypes.c_void_p
    tray = user32.FindWindowW('Shell_TrayWnd', None)
    if tray:
        bar.hWnd = tray
        bar.lParam = state
        ctypes.windll.shell32.SHAppBarMessage(10, ctypes.byref(bar))
        user32.ShowWindow(ctypes.c_void_p(tray), 5)
    # Même réglage dans le registre : c'est lui que Windows lit à l'ouverture de session.
    saved = _get(STUCK_RECTS, 'Settings')
    raw = bytearray.fromhex(saved['value']) if saved and isinstance(saved['value'], str) else b''
    if len(raw) > 8:
        raw[8] = (raw[8] & 0xFE) | (state & 1)
        _set(STUCK_RECTS, 'Settings', bytes(raw), saved['kind'])
    return state


def _start_retrobar(exe):
    subprocess.Popen([exe], cwd=os.path.dirname(exe), creationflags=0x80 | 0x8, close_fds=True)  # priorité haute, détaché


def _retrobar_on(data):
    alone = not _retrobar_running()  # l'état de la barre de Windows est alors bien celui de la personne
    exe = _retrobar_exe() or _install_retrobar()
    if not exe:
        raise RuntimeError("RetroBar n'a pas pu être téléchargé. Installez-le depuis sa page, puis réessayez.")
    settings = _retrobar_settings()
    if settings is None:
        settings = {
            'ShowQuickLaunch': True, 'ShowDesktopButton': False, 'LockTaskbar': True, 'AllowFontSmoothing': False,
            'UseSoftwareRendering': True, 'TaskbarScale': 1.4,
        }
    if settings.get('Theme') != RETROBAR_THEME:
        data.setdefault('retrobarTheme', settings.get('Theme'))
        _save(data)
        settings['Theme'] = RETROBAR_THEME
        _stop_retrobar()
        _write_retrobar_settings(settings)
    if data.get('taskbar') is None:
        # RetroBar arrêtée le temps du réglage : en se fermant, elle remet la barre comme elle l'a trouvée.
        _stop_retrobar()
        data['taskbar'] = _windows_taskbar()
        data['taskbarSure'] = alone
        _save(data)
        _windows_taskbar(1)
        time.sleep(0.5)
    if not _retrobar_running():
        _start_retrobar(exe)
        time.sleep(1.5)
    return exe


def _retrobar_off(data):
    _stop_retrobar()
    _delete(RUN, 'RetroBar')  # lancement automatique réglé dans RetroBar lui-même
    old = data.pop('retrobarTheme', None)
    settings = _retrobar_settings()
    if old and settings:
        settings['Theme'] = old
        _write_retrobar_settings(settings)
    was, sure = data.pop('taskbar', None), data.pop('taskbarSure', False)
    _save(data)
    # Si RetroBar tournait déjà, l'état lu pouvait être le sien : barre toujours visible.
    _windows_taskbar(was if sure and was else 2)


# --- Fond, icônes, ombres, couleurs ---------------------------------------------------

def _refresh_icons():
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)


def _broadcast(area):
    result = ctypes.c_size_t()
    ctypes.windll.user32.SendMessageTimeoutW(ctypes.c_void_p(0xFFFF), 0x1A, ctypes.c_size_t(0), ctypes.c_wchar_p(area), 2, 2000, ctypes.byref(result))


def _set_wallpaper(path):
    if not ctypes.windll.user32.SystemParametersInfoW(20, 0, ctypes.c_wchar_p(path), 3):
        raise RuntimeError("Windows a refusé ce fond d'écran.")


def _asset(name):
    """Copie dans les données : l'image reste valable même si l'appli est déplacée."""
    target = os.path.join(_data_dir, 'style', name)
    if not os.path.exists(target):
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(os.path.join(_app_dir, 'resources', 'style', name), target)
    return target


def _wallpaper_target(data):
    path = data.get('wallpaper')
    return path if path and os.path.exists(path) else _asset('wallpaper.jpg')


def _icon_targets(data):
    own = data.get('icons') or {}
    return {n: own[n] if own.get(n) and os.path.exists(os.path.expandvars(own[n])) else _asset(n + '.ico') for n in ICONS}


def _is_our_wallpaper(data, path):
    """Vrai pour un fond posé par le style, même une image choisie plus tôt."""
    folder = os.path.normcase(os.path.join(_data_dir, 'style')) + os.sep
    path = path or ''
    if os.path.basename(path).lower().startswith('fond-avant'):
        return False
    return os.path.normcase(os.path.expandvars(path)).startswith(folder) or _same_path(path, data.get('wallpaperLive'))


def _still_on(data, part):
    """La partie est-elle déjà en place ? Sinon la personne a changé son style : c'est lui qu'il faudra remettre."""
    if part == 'wallpaper':
        return _is_our_wallpaper(data, _value(DESKTOP, 'Wallpaper'))
    if part == 'icons':
        targets = _icon_targets(data)
        return any(_same_path(_value(ICONS[n][0], ICONS[n][1][0]), targets[n]) for n in ICONS)
    if part == 'colors':
        return _xp_colors()
    return part == 'shadows' and _value(ADVANCED, 'ListviewShadow') == 1


def _keep_wallpaper(data):
    """Copie du fond d'avant : Windows efface ou remplace souvent l'original."""
    live = os.path.expandvars(_value(DESKTOP, 'Wallpaper') or '')
    data.pop('wallpaperBefore', None)
    if os.path.isfile(live):
        copy = os.path.join(_data_dir, 'style', 'fond-avant' + (os.path.splitext(live)[1] or '.jpg'))
        os.makedirs(os.path.dirname(copy), exist_ok=True)
        if not _same_path(live, copy):
            shutil.copyfile(live, copy)
        data['wallpaperBefore'] = copy


def _older_wallpaper(data):
    """PC déjà en style XP avant OptiPC : dernier autre fond dont Windows se souvient."""
    default = os.path.expandvars(DEFAULT_WALLPAPER)
    for i in range(5):
        path = os.path.expandvars(_value(EXPLORER + r'\Wallpapers', 'BackgroundHistoryPath{}'.format(i)) or '')
        if os.path.isfile(path) and not _is_our_wallpaper(data, path) and not _same_path(path, default):
            return path
    return None


def _wallpaper_on(data):
    path = _wallpaper_target(data)
    if 'wallpaper' not in data.get('before', {}) and not _is_our_wallpaper(data, _value(DESKTOP, 'Wallpaper')):
        _keep_wallpaper(data)
    _apply(data, 'wallpaper', [(DESKTOP, 'WallpaperStyle', '10', winreg.REG_SZ), (DESKTOP, 'TileWallpaper', '0', winreg.REG_SZ), (DESKTOP, 'Wallpaper', path, winreg.REG_SZ)])
    _set_wallpaper(path)


def _wallpaper_off(data):
    default = os.path.expandvars(DEFAULT_WALLPAPER)
    known = 'wallpaper' in data.get('before', {})
    _restore(data, 'wallpaper', [(DESKTOP, 'Wallpaper', default, winreg.REG_SZ), (DESKTOP, 'WallpaperStyle', '10', winreg.REG_SZ)])
    path = os.path.expandvars(_value(DESKTOP, 'Wallpaper') or '')
    copy = data.pop('wallpaperBefore', None)
    _save(data)
    if known and not path:
        _set_wallpaper('')  # couleur unie
        return
    if data.get('wallpaperLive') and (not known or _same_path(path, default)):
        path = _older_wallpaper(data) or path
    replaced = os.path.basename(path).lower().startswith('transcoded')  # fichier de travail de Windows, déjà écrasé
    if (replaced or not os.path.isfile(path)) and copy and os.path.isfile(copy):
        path = copy
    _set_wallpaper(path if os.path.isfile(path) else default)


def _icons_on(data):
    values = [(ICONS[n][0], name, path, winreg.REG_EXPAND_SZ) for n, path in _icon_targets(data).items() for name in ICONS[n][1]]
    _apply(data, 'icons', values)
    _refresh_icons()


def _icons_off(data):
    _restore(data, 'icons', [(key, name, default, winreg.REG_EXPAND_SZ) for key, names, default in ICONS.values() for name in names])
    _refresh_icons()


def _shadows_on(data):
    _apply(data, 'shadows', [(ADVANCED, 'ListviewShadow', 1, winreg.REG_DWORD)])
    _broadcast('Environment')


def _shadows_off(data):
    _restore(data, 'shadows', [(ADVANCED, 'ListviewShadow', 0, winreg.REG_DWORD)])
    _broadcast('Environment')


def _color_values(rgb, title_bars):
    r, g, b = rgb
    signed = lambda n: n & 0xFFFFFFFF
    abgr = signed(0xFF000000 | b << 16 | g << 8 | r)
    argb = signed(0xC4000000 | r << 16 | g << 8 | b)
    shades = []
    for mix in (0.65, 0.45, 0.22, 0, -0.18, -0.36, -0.55):
        shades.append(tuple(round(c + (255 - c) * mix) if mix >= 0 else round(c * (1 + mix)) for c in rgb))
    palette = b''.join(struct.pack('4B', *shade, 255) for shade in shades) + struct.pack('4B', 247, 99, 12, 0)
    return [
        (ACCENT, 'AccentPalette', palette.hex(), winreg.REG_BINARY),
        (ACCENT, 'AccentColorMenu', abgr, winreg.REG_DWORD),
        (ACCENT, 'StartColorMenu', signed(0xFF000000 | shades[4][2] << 16 | shades[4][1] << 8 | shades[4][0]), winreg.REG_DWORD),
        (DWM, 'AccentColor', abgr, winreg.REG_DWORD),
        (DWM, 'ColorizationColor', argb, winreg.REG_DWORD),
        (DWM, 'ColorizationAfterglow', argb, winreg.REG_DWORD),
        (DWM, 'ColorPrevalence', title_bars, winreg.REG_DWORD),
    ]


def _light_values():
    return [(PERSONALIZE, 'AppsUseLightTheme', 1, winreg.REG_DWORD), (PERSONALIZE, 'SystemUsesLightTheme', 1, winreg.REG_DWORD)]


def _colors_on(data):
    own = data.get('colors')
    if own:
        values = [(c['key'], c['name'], c['was']['value'], c['was']['kind']) for c in own if c['was']]
    else:
        values = _color_values(XP_BLUE, 1)
    _apply(data, 'colors', _light_values() + values)
    _broadcast('ImmersiveColorSet')


def _colors_off(data):
    _restore(data, 'colors', _light_values() + _color_values(WINDOWS_BLUE, 0))
    _broadcast('ImmersiveColorSet')


# --- OptiPC elle-même : fenêtre, logo et raccourcis ---------------------------------------

def app_on():
    return _load().get('app') is True


def app_icon():
    """Logo de la fenêtre : celui du style, ou l'habituel."""
    return os.path.join(_app_dir, 'resources', 'style', 'optipc-xp.ico') if app_on() else os.path.join(_app_dir, 'resources', 'icon.ico')


def refresh_shortcuts():
    """Raccourcis d'OptiPC déjà présents : même logo que la fenêtre. Refait à l'ouverture, car l'installateur les recrée."""
    data = _load()
    if winreg is None or data.get('app') is not True:
        return
    icon = _asset('optipc-xp.ico')
    kept = data.setdefault('shortcuts', {})
    for path in shortcuts.paths():
        try:
            old = shortcuts.set_icon(path, icon, target=os.path.join(os.path.dirname(_app_dir), 'OptiPC.exe'))
        except OSError:
            continue  # raccourci protégé : il garde son image
        if old and not _same_path(old[0], icon):
            kept[path] = old
    _save(data)


def _app_on(data):
    data['app'] = True
    _save(data)
    refresh_shortcuts()


def _app_off(data):
    data['app'] = False
    for path, old in data.pop('shortcuts', {}).items():
        try:
            if os.path.isfile(path):
                shortcuts.set_icon(path, *old)
        except OSError:
            pass
    _save(data)


def follow():
    """Première ouverture avec un style XP déjà activé : OptiPC le prend aussi."""
    data = _load()
    if winreg is None or not data or 'app' in data:
        return
    parts = info()['parts']
    data = _load()
    data['app'] = parts['retrobar'] and parts['colors']
    _save(data)


# --- État -----------------------------------------------------------------------------

def _xp_colors():
    accent = _value(DWM, 'AccentColor')
    light = _value(PERSONALIZE, 'AppsUseLightTheme') == 1 and _value(PERSONALIZE, 'SystemUsesLightTheme') == 1
    return light and _is_blue(accent) and accent != _color_values(WINDOWS_BLUE, 0)[3][2]


def _is_blue(abgr):
    if not isinstance(abgr, int):
        return False
    r, g, b = abgr & 0xFF, abgr >> 8 & 0xFF, abgr >> 16 & 0xFF
    return b > 150 and b > g + 40 and b > r + 80


def _adopt():
    """Première ouverture sur un PC déjà en style XP : garde SES images et couleurs comme modèle."""
    data = {'version': 1}
    theme = (_retrobar_settings() or {}).get('Theme') or ''
    if theme.startswith('Windows XP'):
        folder = os.path.join(_data_dir, 'style')
        os.makedirs(folder, exist_ok=True)
        live = os.path.expandvars(_value(DESKTOP, 'Wallpaper') or '')
        if os.path.isfile(live):
            copy = os.path.join(folder, 'mon-fond' + (os.path.splitext(live)[1] or '.jpg'))
            shutil.copyfile(live, copy)
            data.update(wallpaper=copy, wallpaperLive=live)
        icons = {}
        for name, (key, names, _default) in ICONS.items():
            path = _value(key, names[0]) or ''
            if os.path.expandvars(path.split(',')[0]).lower().endswith('.ico') and os.path.isfile(os.path.expandvars(path.split(',')[0])):
                icons[name] = path.split(',')[0]
        data['icons'] = icons
        if _is_blue(_value(DWM, 'AccentColor') or _value(ACCENT, 'AccentColorMenu')):
            data['colors'] = [{'key': key, 'name': name, 'was': _get(key, name)} for key, name, _v, _k in _color_values(XP_BLUE, 1)]
    _save(data)
    return data


def _hide_added_icons(data):
    """La 1.6.0 affichait Ce PC, Documents et Réseau sur le bureau : remet l'affichage d'avant."""
    kept = data.get('before', {}).get('icons') or []
    added = [item for item in kept if item['key'] == SHOWN]
    if not added:
        return
    for item in added:
        if item['was'] is None:
            _delete(SHOWN, item['name'])
        else:
            _set(SHOWN, item['name'], item['was']['value'], item['was']['kind'])
    data['before']['icons'] = [item for item in kept if item['key'] != SHOWN]
    _save(data)
    _refresh_icons()


def info():
    if winreg is None:
        return None
    data = _load() or _adopt()
    _hide_added_icons(data)
    exe = _retrobar_exe()
    theme = (_retrobar_settings() or {}).get('Theme') or ''
    wallpaper = _value(DESKTOP, 'Wallpaper')
    icons = _icon_targets(data)
    running = bool(exe) and theme.startswith('Windows XP') and _retrobar_running()
    arrows = _value(SHELL_ICONS, '29', winreg.HKEY_LOCAL_MACHINE) or ''
    # À refaire : lancement par l'ancienne méthode, ou icône vide de la 1.6.0 que Windows affichait en noir.
    redo = [name for name, yes in (('retrobar', running and data.get('autostart') != AUTOSTART), ('arrows', any(old in arrows.lower() for old in ('sans-fleche.ico', 'sans-fleche-2.ico', 'sans-fleche-3.ico', '\\icons\\blank.ico')))) if yes]
    return {
        'redo': redo,
        'installed': bool(exe),
        'ownImage': bool(data.get('wallpaper')),
        'parts': {
            'retrobar': running and 'retrobar' not in redo,
            'wallpaper': _same_path(wallpaper, _wallpaper_target(data)) or _same_path(wallpaper, data.get('wallpaperLive')),
            'icons': _same_path(_value(*[ICONS['pc'][0], '']), icons['pc']) and _same_path(_value(ICONS['bin-empty'][0], 'empty'), icons['bin-empty']),
            'arrows': bool(arrows) and 'arrows' not in redo,
            'shadows': _value(ADVANCED, 'ListviewShadow') == 1,
            'colors': _xp_colors(),
            'app': data.get('app') is True,
        },
    }


def set_image(path):
    """Image choisie par la personne : copiée, puis appliquée."""
    data = _load() or _adopt()
    if 'wallpaper' in data.get('before', {}) and not _still_on(data, 'wallpaper'):
        del data['before']['wallpaper']
    copy = os.path.join(_data_dir, 'style', 'mon-fond-{}{}'.format(int(time.time()), os.path.splitext(path)[1].lower()))
    os.makedirs(os.path.dirname(copy), exist_ok=True)
    shutil.copyfile(path, copy)
    data['wallpaper'] = copy
    data.pop('wallpaperLive', None)
    _save(data)
    _wallpaper_on(data)


ON = {'retrobar': _retrobar_on, 'wallpaper': _wallpaper_on, 'icons': _icons_on, 'shadows': _shadows_on, 'colors': _colors_on, 'app': _app_on}
OFF = {'retrobar': _retrobar_off, 'wallpaper': _wallpaper_off, 'icons': _icons_off, 'shadows': _shadows_off, 'colors': _colors_off, 'app': _app_off}


def set_part(part, on):
    data = _load() or _adopt()
    if on and part in data.get('before', {}) and not _still_on(data, part):
        del data['before'][part]
    return (ON if on else OFF)[part](data)


def autostart_done(on):
    data = _load()
    data['autostart'] = AUTOSTART if on else 0
    _save(data)


def _explorer_running():
    code, out, _err, _t = _run(['tasklist.exe', '/FI', 'IMAGENAME eq explorer.exe', '/FO', 'CSV', '/NH'], 15000)
    return code == 0 and 'explorer.exe' in out.lower()


def restart_desktop():
    """Relance le bureau avec un cache d'icônes neuf : la flèche change sans redémarrer le PC."""
    _delete(SHELL_ICONS, '29')  # essai de la 1.7.1, que Windows ignore
    exe = _retrobar_exe() if _retrobar_running() else None
    if exe:
        _stop_retrobar()
    folder = os.path.join(os.environ.get('LOCALAPPDATA') or '', 'Microsoft', 'Windows', 'Explorer')
    removed = set()
    try:
        _run(['taskkill.exe', '/F', '/IM', 'explorer.exe'], 10000)
        # Le bureau se relance vite : efface l'ancien cache d'icônes dans l'intervalle.
        for _ in range(60):
            for path in glob.glob(os.path.join(folder, 'iconcache_*.db')):
                try:
                    os.remove(path)
                    removed.add(path)
                except OSError:
                    pass
            time.sleep(0.02)
    finally:
        if not _explorer_running():
            subprocess.Popen([os.path.join(os.environ.get('SystemRoot') or r'C:\Windows', 'explorer.exe')], close_fds=True)
        time.sleep(4)
        if exe:
            _start_retrobar(exe)
    _refresh_icons()
    return len(removed)


def admin_request(parts, on):
    """Ce que admin-helper.ps1 doit faire pour ces parties, ou None."""
    request = {}
    if 'retrobar' in parts:
        exe = _retrobar_exe()
        if exe:
            request.update(autostart=on, exe=exe, guard=os.path.join(_app_dir, 'resources', 'style', 'barre-xp.exe'), user='{}\\{}'.format(os.environ.get('USERDOMAIN', '.'), os.environ.get('USERNAME', '')))
    if 'arrows' in parts:
        local = os.environ.get('LOCALAPPDATA') or ''
        request.update(arrows=on, blank=os.path.join(_app_dir, 'resources', 'style', 'blank.ico'),
                       iconCache=os.path.join(local, 'Microsoft', 'Windows', 'Explorer'))
    return request or None
