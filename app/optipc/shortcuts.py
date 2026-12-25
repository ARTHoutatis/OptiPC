"""Change l'image des raccourcis d'OptiPC déjà présents. N'en crée et n'en supprime aucun."""
import ctypes
import os
from ctypes import wintypes

DESKTOP, PROGRAMS, APPDATA = 0x10, 0x02, 0x1A
NAME = 'OptiPC.lnk'


class _Guid(ctypes.Structure):
    _fields_ = [('a', ctypes.c_ulong), ('b', ctypes.c_ushort), ('c', ctypes.c_ushort), ('d', ctypes.c_ubyte * 8)]


def _shell_guid(first):
    return _Guid(first, 0, 0, (ctypes.c_ubyte * 8)(0xC0, 0, 0, 0, 0, 0, 0, 0x46))


SHELL_LINK, I_SHELL_LINK, I_PERSIST_FILE = 0x21401, 0x214F9, 0x10B


def _call(obj, index, *args):
    """Appelle la méthode n° index de l'objet Windows. args : couples (type, valeur)."""
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    method = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *[kind for kind, _ in args])(table[index])
    if method(obj, *[value for _, value in args]) < 0:
        raise OSError('raccourci')


def folder(kind):
    path = ctypes.create_unicode_buffer(260)
    return path.value if ctypes.windll.shell32.SHGetFolderPathW(None, kind, None, 0, path) == 0 else ''


def paths():
    pinned = os.path.join(folder(APPDATA), 'Microsoft', 'Internet Explorer', 'Quick Launch')
    places = [folder(DESKTOP), folder(PROGRAMS), pinned, os.path.join(pinned, 'User Pinned', 'TaskBar'), os.path.join(pinned, 'User Pinned', 'StartMenu')]
    return [os.path.join(p, NAME) for p in places if p and os.path.isfile(os.path.join(p, NAME))]


def set_icon(path, icon, index=0, target=None):
    """Pose l'image et renvoie l'ancienne : [fichier, numéro]. None s'il ouvre un autre programme que `target`."""
    ole32 = ctypes.windll.ole32
    ole32.CoInitializeEx(None, 0x2 | 0x4)
    link, disk, wanted = ctypes.c_void_p(), ctypes.c_void_p(), _shell_guid(I_PERSIST_FILE)
    if ole32.CoCreateInstance(ctypes.byref(_shell_guid(SHELL_LINK)), None, 1, ctypes.byref(_shell_guid(I_SHELL_LINK)), ctypes.byref(link)) < 0:
        raise OSError('raccourci')
    try:
        _call(link, 0, (ctypes.c_void_p, ctypes.addressof(wanted)), (ctypes.c_void_p, ctypes.addressof(disk)))
        _call(disk, 5, (wintypes.LPCWSTR, path), (wintypes.DWORD, 2))
        if target:
            opens = ctypes.create_unicode_buffer(1024)
            _call(link, 3, (wintypes.LPWSTR, opens), (ctypes.c_int, 1024), (ctypes.c_void_p, None), (wintypes.DWORD, 0))
            # Glissé depuis le menu Démarrer, un raccourci ouvre l'autre raccourci : c'est aussi le nôtre.
            if opens.value.lower().endswith('.exe') and os.path.normcase(opens.value) != os.path.normcase(target):
                return None
        old, number = ctypes.create_unicode_buffer(1024), ctypes.c_int()
        _call(link, 16, (wintypes.LPWSTR, old), (ctypes.c_int, 1024), (ctypes.c_void_p, ctypes.addressof(number)))
        if (old.value, number.value) != (icon, index):
            _call(link, 17, (wintypes.LPCWSTR, icon), (ctypes.c_int, index))
            _call(disk, 6, (wintypes.LPCWSTR, path), (wintypes.BOOL, True))
            ctypes.windll.shell32.SHChangeNotify(0x2000, 0x5, ctypes.c_wchar_p(path), None)
        return [old.value, number.value]
    finally:
        for obj in (disk, link):
            if obj:
                _call(obj, 2)
