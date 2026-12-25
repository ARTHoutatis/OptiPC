"""Lectures directes, sans PowerShell : place libre, corbeille et compression du lecteur."""
import ctypes
import os
import random
import shutil
import time

COMPRESSED = 0x800
REPARSE_POINT = 0x400
DIRECTORY = 0x10
FSCTL_GET_COMPRESSION = 0x9003C
UNREADABLE = 0xFFFFFFFF


def usage(drive):
    """Place totale, libre et prise. None si le lecteur ne répond pas."""
    try:
        space = shutil.disk_usage(drive + '\\' if drive.endswith(':') else drive)
    except OSError:
        return None
    return {'totalBytes': space.total, 'freeBytes': space.free, 'usedBytes': space.total - space.free}


class _RecycleInfo(ctypes.Structure):
    _fields_ = [('cbSize', ctypes.c_ulong), ('size', ctypes.c_longlong), ('items', ctypes.c_longlong)]


def recycle_bin():
    """Taille et nombre d'éléments de la corbeille, tous lecteurs confondus."""
    info = _RecycleInfo()
    info.cbSize = ctypes.sizeof(info)
    try:
        ok = ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) == 0
    except (OSError, AttributeError):
        ok = False
    return {'id': 'recycle-bin', 'bytes': info.size if ok else 0, 'files': info.items if ok else 0, 'accessible': ok}


def _is_compressed(path):
    """Réponse de Windows pour ce dossier : True, False, ou None s'il n'a pas pu être lu.
    À la racine du disque, c'est la case « Compresser ce lecteur » de ses propriétés."""
    kernel32 = ctypes.windll.kernel32
    flags = kernel32.GetFileAttributesW(path) & UNREADABLE
    if flags != UNREADABLE and flags & COMPRESSED:
        return True
    kernel32.CreateFileW.restype = ctypes.c_void_p
    handle = kernel32.CreateFileW(path, 0, 7, None, 3, 0x02000000, None)
    if handle and handle != ctypes.c_void_p(-1).value:
        try:
            state, size = ctypes.c_ushort(), ctypes.c_ulong()
            if kernel32.DeviceIoControl(ctypes.c_void_p(handle), FSCTL_GET_COMPRESSION, None, 0, ctypes.byref(state), 2, ctypes.byref(size), None):
                return state.value != 0
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
    return None if flags == UNREADABLE else False


def _flags(entry):
    return entry.stat(follow_symlinks=False).st_file_attributes


def _count_compressed(folders, seconds, limit):
    """Regarde de vrais fichiers un peu partout dans ces dossiers. Renvoie (fichiers vus, fichiers compressés)."""
    until = time.monotonic() + seconds
    pick = random.Random(1)  # toujours le même parcours : la réponse ne change pas d'une fois à l'autre
    waiting = [f for f in folders if f]
    seen = packed = 0
    while waiting and seen < limit and time.monotonic() < until:
        i = pick.randrange(len(waiting))
        waiting[i], waiting[-1] = waiting[-1], waiting[i]
        here = 0
        try:
            with os.scandir(waiting.pop()) as entries:
                for entry in entries:
                    try:
                        flags = _flags(entry)
                    except (OSError, AttributeError):
                        continue
                    if flags & REPARSE_POINT:
                        continue
                    if flags & DIRECTORY:
                        waiting.append(entry.path)
                    elif here < 200:
                        here += 1
                        seen += 1
                        packed += 1 if flags & COMPRESSED else 0
        except OSError:
            continue
    return seen, packed


def compression(drive, thorough=False):
    """Le disque est-il compressé ? True ou False. None seulement si Windows n'a rien laissé lire.
    Oui si la case de Windows est cochée, ou si la plupart des programmes ou des fichiers personnels le sont encore."""
    env = os.environ.get
    seconds, limit = (6, 60000) if thorough else (0.7, 5000)
    box = _is_compressed(drive + '\\')
    parts, total = [], 0
    for name, folders in (('programs', [env('ProgramFiles'), env('ProgramFiles(x86)')]), ('files', [env('USERPROFILE')])):
        seen, packed = _count_compressed(folders, seconds, limit)
        total += seen
        if seen >= 50 and packed * 2 >= seen:
            parts.append(name)
    return {'compressed': True if box or parts else None if box is None and not total else False, 'compressedBox': box, 'compressedParts': parts}
