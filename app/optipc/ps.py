"""Exécution de PowerShell et de commandes natives, avec délai maximal."""
import ctypes
import json
import os
import subprocess

CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008


def _decode(data):
    if data is None:
        return ''
    if isinstance(data, bytes):
        return data.decode('utf-8', errors='replace')
    return data


def _run(argv, timeout_ms=0, capture_stdout=True, capture_stderr=True):
    """Lance un programme et attend sa fin. Retourne (code, stdout, stderr, timed_out)."""
    try:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if capture_stdout else subprocess.DEVNULL,
            stderr=subprocess.PIPE if capture_stderr else subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
        )
    except OSError as exc:
        return -1, '', str(exc), False

    timed_out = False
    try:
        out, err = proc.communicate(timeout=(timeout_ms / 1000.0) if timeout_ms else None)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            proc.kill()
        except OSError:
            pass
        try:
            out, err = proc.communicate(timeout=5)
        except Exception:
            out, err = b'', b''
    return proc.returncode, _decode(out), _decode(err), timed_out


def _powershell_prefix():
    return ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass']


def run_powershell_file(script_path, args=None, timeout_ms=0):
    argv = _powershell_prefix() + ['-File', script_path] + list(args or [])
    code, out, err, timed_out = _run(argv, timeout_ms)
    return {'code': code, 'stdout': out, 'stderr': err, 'timedOut': timed_out}


def parse_json_loose(text):
    if not text:
        return None
    start = text.find('{')
    end = text.rfind('}')
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except (ValueError, TypeError):
        return None


def run_exe(file, args, timeout_ms=15000):
    code, _out, err, _timed_out = _run([file] + list(args), timeout_ms, capture_stdout=False)
    return {'code': code, 'stderr': err}


class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [
        ('cbSize', ctypes.c_ulong), ('fMask', ctypes.c_ulong), ('hwnd', ctypes.c_void_p),
        ('lpVerb', ctypes.c_wchar_p), ('lpFile', ctypes.c_wchar_p), ('lpParameters', ctypes.c_wchar_p), ('lpDirectory', ctypes.c_wchar_p),
        ('nShow', ctypes.c_int), ('hInstApp', ctypes.c_void_p), ('lpIDList', ctypes.c_void_p), ('lpClass', ctypes.c_wchar_p),
        ('hkeyClass', ctypes.c_void_p), ('dwHotKey', ctypes.c_ulong), ('hIcon', ctypes.c_void_p), ('hProcess', ctypes.c_void_p),
    ]


def _own_window():
    """Notre fenêtre si elle est au premier plan : la demande d'accord s'affiche alors par-dessus."""
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    hwnd = user32.GetForegroundWindow()
    pid = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
    return hwnd if pid.value == os.getpid() else None


def _run_as_admin(arguments):
    """Ouvre directement la demande d'accord de Windows. None si Windows n'a pas pu l'ouvrir."""
    try:
        shell32 = ctypes.WinDLL('shell32', use_last_error=True)
        ctypes.windll.ole32.CoInitializeEx(None, 0x2 | 0x4)
        info = _ShellExecuteInfo()
        info.cbSize = ctypes.sizeof(info)
        info.fMask = 0x40 | 0x100 | 0x400  # garde le processus, attend la réponse, sans message d'erreur de Windows
        info.hwnd = _own_window()
        info.lpVerb = 'runas'
        info.lpFile = os.path.join(os.environ.get('SystemRoot') or r'C:\Windows', 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
        info.lpParameters = arguments
        info.nShow = 0
        if shell32.ShellExecuteExW(ctypes.byref(info)):
            return {'ok': True, 'cancelled': False, 'started': True, 'process': info.hProcess}
        if ctypes.get_last_error() == 1223:
            return {'ok': True, 'cancelled': True, 'started': False}
    except (OSError, AttributeError):
        pass
    return None


def process_ended(handle):
    """Vrai si le processus lancé en administrateur est terminé."""
    if not handle:
        return False
    kernel32 = ctypes.windll.kernel32
    return kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0


def launch_elevated_helper(helper_path, plan_path):
    """Lance admin-helper.ps1 avec les droits administrateur (fenêtre UAC).

    La commande reste lisible (« -File ») : Windows et les antivirus voient quel script est lancé.
    """
    arguments = subprocess.list2cmdline(_powershell_prefix()[1:] + ['-File', helper_path, '-PlanPath', plan_path])
    return _run_as_admin(arguments) or {'ok': False, 'cancelled': False, 'started': False}
