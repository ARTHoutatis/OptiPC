"""Vieux téléchargements : liste, puis envoi à la corbeille de Windows (récupérable)."""
import ctypes
import os
import re
import stat as statmod
import time

MIN_AGE_S = 30 * 86400
CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000  # fichiers OneDrive absents du disque
MAX_LISTED = 200


def downloads_dir():
    """Dossier Téléchargements réel, même s'il a été déplacé."""
    try:
        import winreg

        key = r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders'
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            value = winreg.QueryValueEx(k, '{374DE290-123F-4565-9164-39C4925E467B}')[0]
        path = os.path.expandvars(value)
        if os.path.isdir(path):
            return path
    except (ImportError, OSError):
        pass
    return os.path.join(os.path.expanduser('~'), 'Downloads')


def _is_safe_root(path):
    """Refuse un dossier Téléchargements réglé sur un disque entier ou sur le dossier personnel."""
    full = os.path.normcase(os.path.abspath(path))
    home = os.path.normcase(os.path.abspath(os.path.expanduser('~')))
    return os.path.dirname(full) != full and full != home and not home.startswith(full + os.sep)


def _measure(path):
    """(octets, date la plus récente, fichiers) ; None si une partie est illisible ou seulement en ligne."""
    total = files = 0
    newest = 0.0
    stack = [path]
    while stack:
        current = stack.pop()
        st = os.lstat(current)
        if statmod.S_ISLNK(st.st_mode) or getattr(st, 'st_file_attributes', 0) & CLOUD_ONLY:
            return None
        isjunction = getattr(os.path, 'isjunction', None)
        if isjunction and isjunction(current):
            return None
        # La date de création compte aussi : un fichier extrait d'un zip garde une vieille date de modification.
        newest = max(newest, st.st_mtime, st.st_ctime)
        if statmod.S_ISDIR(st.st_mode):
            with os.scandir(current) as it:
                stack.extend(e.path for e in it)
        else:
            total += st.st_size
            files += 1
    return total, newest, files


def list_old(root=None, now=None):
    """Éléments (fichiers ou dossiers entiers) dont rien n'a bougé depuis 30 jours."""
    root = root or downloads_dir()
    now = now or time.time()
    if not _is_safe_root(root):
        return []
    out = []
    try:
        names = os.listdir(root)
    except OSError:
        return []
    for name in names:
        if name.lower() == 'desktop.ini' or re.search(r'\.(crdownload|part|partial|tmp)$', name, re.IGNORECASE):
            continue
        path = os.path.join(root, name)
        try:
            measured = _measure(path)
        except OSError:
            continue
        if measured and now - measured[1] >= MIN_AGE_S:
            out.append({'path': path, 'name': name, 'bytes': measured[0], 'files': max(1, measured[2])})
    return sorted(out, key=lambda x: -x['bytes'])


def scan():
    items = list_old()
    return {
        'id': 'downloads',
        'bytes': sum(i['bytes'] for i in items),
        'files': len(items),
        'accessible': True,
        'items': [{'name': i['name'], 'bytes': i['bytes']} for i in items[:MAX_LISTED]],
    }


class _FileOp(ctypes.Structure):
    _fields_ = [
        ('hwnd', ctypes.c_void_p),
        ('wFunc', ctypes.c_uint),
        ('pFrom', ctypes.c_wchar_p),
        ('pTo', ctypes.c_wchar_p),
        ('fFlags', ctypes.c_ushort),
        ('fAnyOperationsAborted', ctypes.c_int),
        ('hNameMappings', ctypes.c_void_p),
        ('lpszProgressTitle', ctypes.c_wchar_p),
    ]


def _recycle(path):
    # Supprimer + annulable, sans fenêtre, sauf si Windows devait effacer définitivement.
    buffer = ctypes.create_unicode_buffer(path + '\0')
    op = _FileOp()
    op.wFunc = 3
    op.pFrom = ctypes.cast(buffer, ctypes.c_wchar_p)
    op.fFlags = 0x0040 | 0x0010 | 0x0004 | 0x0400 | 0x4000
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return code == 0 and not op.fAnyOperationsAborted and not os.path.lexists(path)


def recycle_old(names, on_progress=None):
    """Seulement les éléments choisis, et seulement s'ils sont toujours anciens."""
    wanted = set(names or [])
    items = [i for i in list_old() if i['name'] in wanted]
    moved = moved_bytes = failed = 0
    for i, item in enumerate(items, 1):
        if _recycle(item['path']):
            moved += 1
            moved_bytes += item['bytes']
        else:
            failed += 1
        if on_progress:
            on_progress(i, len(items))
    return {'moved': moved, 'bytes': moved_bytes, 'failed': failed}
