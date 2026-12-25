"""Fenêtre principale (pywebview / WebView2) et intégration Windows."""
import ctypes
import ctypes.wintypes as wintypes
import os
import shutil
import time

import webview

from . import backend, style

_window = None
_form = None
_maximized = False

SW_RESTORE = 9
WM_NCLBUTTONDOWN = 0xA1
HTCAPTION = 2
SPI_GETWORKAREA = 0x0030

HT = {
    'left': 10,
    'right': 11,
    'top': 12,
    'topleft': 13,
    'topright': 14,
    'bottom': 15,
    'bottomleft': 16,
    'bottomright': 17,
}


class _Rect(ctypes.Structure):
    _fields_ = [('left', wintypes.LONG), ('top', wintypes.LONG), ('right', wintypes.LONG), ('bottom', wintypes.LONG)]


def _single_instance():
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    handle = kernel32.CreateMutexW(None, False, 'Local\\OptiPC-SingleInstance')
    already = ctypes.get_last_error() == 183
    if already:
        user32 = ctypes.WinDLL('user32', use_last_error=True)
        user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowW.restype = wintypes.HWND
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL
        hwnd = user32.FindWindowW(None, 'OptiPC')
        if hwnd:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
            user32.SetForegroundWindow(hwnd)
        return True, handle
    return False, handle


def _work_area():
    rect = _Rect()
    try:
        ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
        if rect.right > rect.left and rect.bottom > rect.top:
            return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
    except Exception:
        pass
    return 0, 0, 1920, 1040


def _get_form():
    global _form
    if _form is not None:
        return _form
    try:
        native = _window.native
        _form = getattr(native, 'browser_form', None) or getattr(native, 'form', None) or native
    except Exception:
        _form = None
    return _form


def apply_icon():
    """Logo de la fenêtre et de la barre des tâches, selon le style choisi."""
    try:
        from System import Action
        from System.Drawing import Icon

        form = _get_form()
        if form is None:
            return

        def set_icon():
            form.Icon = Icon(style.app_icon())

        form.Invoke(Action(set_icon))
    except Exception:
        pass


def _is_maximized():
    try:
        form = _get_form()
        if form is not None:
            return int(form.WindowState) == 2
    except Exception:
        pass
    return _maximized


def window_action(action):
    win = _window
    if not win:
        return False
    if action == 'close':
        try:
            win.destroy()
        except Exception:
            pass
        return True
    if action == 'drag':
        try:
            form = _get_form()
            hwnd = int(form.Handle.ToInt64())
            user32 = ctypes.windll.user32
            user32.ReleaseCapture()
            user32.SendMessageW(wintypes.HWND(hwnd), WM_NCLBUTTONDOWN, HTCAPTION, 0)
        except Exception:
            pass
        return True
    if action == 'minimize':
        try:
            win.minimize()
        except Exception:
            pass
        return True
    if action == 'toggle':
        global _maximized
        try:
            if _is_maximized():
                win.restore()
                _maximized = False
            else:
                win.maximize()
                _maximized = True
            return _maximized
        except Exception:
            return _maximized
    return False


def resize_start(edge):
    code = HT.get(edge)
    if code is None:
        return False
    try:
        form = _get_form()
        hwnd = int(form.Handle.ToInt64())
        user32 = ctypes.windll.user32
        user32.ReleaseCapture()
        user32.SendMessageW(wintypes.HWND(hwnd), WM_NCLBUTTONDOWN, code, 0)
        return True
    except Exception:
        return False


def _page_color():
    """Couleur de la fenêtre avant l'affichage de la page : la même que l'interface."""
    if style.app_on():
        return '#ECE9D8'
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
            light = winreg.QueryValueEx(key, 'AppsUseLightTheme')[0] != 0
    except OSError:
        light = True
    return '#F3F5F9' if light else '#0F141C'


def _serve_pages():
    """Après une mise à jour, la fenêtre doit lire les nouveaux fichiers, jamais une copie gardée.
    La page arrive déjà dans le bon style : rien ne clignote à l'ouverture."""
    from webview import http

    original = http.bottle.static_file

    def static_file(filename, root, **kwargs):
        if filename.endswith('index.html') and style.app_on():
            with open(os.path.join(root, filename), 'r', encoding='utf-8') as f:
                page = f.read().replace('<html lang="fr">', '<html lang="fr" data-style="xp">')
            return http.bottle.HTTPResponse(page, headers={'Content-Type': 'text/html; charset=UTF-8', 'Cache-Control': 'no-store'})
        kwargs['headers'] = dict(kwargs.get('headers') or {}, **{'Cache-Control': 'no-store'})
        return original(filename, root, **kwargs)

    http.bottle.static_file = static_file


def start(app_dir, user_data_dir, renderer_dir, api, func=None):
    global _window
    already, _handle = _single_instance()
    if already:
        return

    backend.configure(app_dir, user_data_dir)
    try:
        style.follow()
    except Exception:  # une question d'allure ne doit jamais empêcher l'ouverture
        pass
    left, top, width, height = _work_area()
    win_width = min(1320, width)
    win_height = min(890, height)
    min_width = min(1120, width)
    min_height = min(740, height)
    x = left + max(0, (width - win_width) // 2)
    y = top + max(0, (height - win_height) // 2)

    _window = webview.create_window(
        'OptiPC',
        url=os.path.join(renderer_dir, 'index.html'),
        js_api=api,
        width=win_width,
        height=win_height,
        x=x,
        y=y,
        min_size=(min_width, min_height),
        frameless=True,
        easy_drag=False,
        background_color=_page_color(),
        text_select=False,
        zoomable=False,
    )
    backend.WINDOW = _window

    def runner():
        for _ in range(60):
            if _window is not None and _window.native is not None:
                break
            time.sleep(0.05)
        apply_icon()
        style.refresh_shortcuts()
        if func is not None:
            func()

    _serve_pages()
    # « webview » contenait d'anciennes copies de l'interface (jusqu'à la 1.6.0).
    storage = os.path.join(user_data_dir, 'webview2')
    shutil.rmtree(os.path.join(user_data_dir, 'webview'), ignore_errors=True)
    webview.start(
        func=runner,
        gui='edgechromium',
        debug=False,
        private_mode=False,
        storage_path=storage,
    )
