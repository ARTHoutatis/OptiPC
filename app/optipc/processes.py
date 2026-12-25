"""Applis ouvertes : mémoire et processeur utilisés. Lecture directe de Windows, sans PowerShell."""
import ctypes
import os
import time

from . import machine

SAMPLE_SECONDS = 0.8
SHOWN = 8
SHOW_BYTES = 30 * 1024 * 1024
SHOW_CPU = 10
_names = {}  # description de chaque programme, lue une seule fois


class _Text(ctypes.Structure):
    _fields_ = [('length', ctypes.c_ushort), ('maximum', ctypes.c_ushort), ('buffer', ctypes.c_void_p)]


class _Process(ctypes.Structure):
    _fields_ = [
        ('next', ctypes.c_ulong), ('threads', ctypes.c_ulong), ('private', ctypes.c_longlong), ('faults', ctypes.c_ulong), ('peak', ctypes.c_ulong),
        ('cycles', ctypes.c_ulonglong), ('created', ctypes.c_longlong), ('user', ctypes.c_longlong), ('kernel', ctypes.c_longlong),
        ('image', _Text), ('priority', ctypes.c_long), ('pid', ctypes.c_size_t), ('parent', ctypes.c_size_t), ('handles', ctypes.c_ulong), ('session', ctypes.c_ulong),
        ('key', ctypes.c_size_t), ('peakVirtual', ctypes.c_size_t), ('virtual', ctypes.c_size_t), ('pageFaults', ctypes.c_ulong), ('peakSet', ctypes.c_size_t), ('set', ctypes.c_size_t),
    ]


def _snapshot():
    """{pid: (parent, nom, octets, temps processeur)} pour tous les programmes ouverts."""
    query = ctypes.windll.ntdll.NtQuerySystemInformation
    size = ctypes.c_ulong(1 << 20)
    for _ in range(6):
        data = ctypes.create_string_buffer(size.value)
        status = query(5, data, size, ctypes.byref(size)) & 0xFFFFFFFF
        if status != 0xC0000004:  # tampon trop petit
            break
        size.value += 1 << 18
    if status:
        raise OSError('NtQuerySystemInformation')
    found = {}
    at = 0
    while True:
        p = _Process.from_buffer(data, at)
        name = ctypes.wstring_at(p.image.buffer, p.image.length // 2) if p.image.buffer else ''
        found[p.pid] = (p.parent, name, p.private or p.set, p.user + p.kernel)
        if not p.next:
            return found
        at += p.next


def _path(pid):
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x1000, False, ctypes.c_ulong(pid))
    if not handle:
        return ''
    try:
        size = ctypes.c_ulong(1024)
        text = ctypes.create_unicode_buffer(size.value)
        return text.value if kernel32.QueryFullProcessImageNameW(ctypes.c_void_p(handle), 0, text, ctypes.byref(size)) else ''
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))


def _description(path):
    """Nom lisible inscrit dans le programme : « Google Chrome » pour chrome.exe."""
    version = ctypes.windll.version
    size = version.GetFileVersionInfoSizeW(path, None)
    if not size:
        return ''
    data = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path, 0, size, data):
        return ''
    found, length = ctypes.c_void_p(), ctypes.c_uint()

    def value(key):
        return version.VerQueryValueW(data, key, ctypes.byref(found), ctypes.byref(length)) and length.value

    if not value('\\VarFileInfo\\Translation') or length.value < 4:
        return ''
    lang, page = ctypes.cast(found, ctypes.POINTER(ctypes.c_ushort * 2)).contents
    if not value('\\StringFileInfo\\{:04x}{:04x}\\FileDescription'.format(lang, page)):
        return ''
    return ctypes.wstring_at(found, length.value).split('\0')[0].strip()


def _label(path, name):
    if path not in _names:
        _names[path] = _description(path) or os.path.splitext(name)[0]
    return _names[path]


def _family(processes, root):
    """Le programme et tous ceux qu'il a lancés."""
    own = {root}
    added = True
    while added:
        extra = {pid for pid, p in processes.items() if p[0] in own and pid not in own}
        own |= extra
        added = bool(extra)
    return own


def usage():
    before, started = _snapshot(), time.monotonic()
    time.sleep(SAMPLE_SECONDS)
    after = _snapshot()
    span = (time.monotonic() - started) * 1e7 * (os.cpu_count() or 1)  # unités de 100 ns, tous cœurs confondus
    windows = (os.environ.get('SystemRoot') or r'C:\Windows').lower() + '\\'
    own = _family(after, os.getpid())
    apps, system, ours = {}, [0, 0], [0, 0]
    for pid, (_, name, size, spent) in after.items():
        if pid == 0:
            continue
        worked = spent - before[pid][3] if pid in before else 0
        path = '' if pid in own else _path(pid)
        if pid in own:
            group = ours
        elif not path or path.lower().startswith(windows):
            group = system
        else:
            group = apps.setdefault(_label(path, name), [0, 0])
        group[0] += size
        group[1] += max(0, worked)
    percent = lambda worked: min(100, round(100 * worked / span))
    rows = [{'name': name, 'bytes': g[0], 'cpu': percent(g[1])} for name, g in apps.items()]
    rows.sort(key=lambda r: -r['bytes'])
    memory = machine.memory()
    return {
        'ok': True,
        'apps': [r for i, r in enumerate(rows) if (i < SHOWN and r['bytes'] >= SHOW_BYTES) or r['cpu'] >= SHOW_CPU],
        'systemBytes': system[0], 'systemCpu': percent(system[1]),
        'ownBytes': ours[0], 'ownCpu': percent(ours[1]),
        'cpu': percent(sum(g[1] for g in apps.values()) + system[1] + ours[1]),
        'totalBytes': memory['total'], 'freeBytes': memory['free'],
    }
