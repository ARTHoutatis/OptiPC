"""Charge en direct, début de la session Windows et rapport de « Mon PC »."""
import ctypes
import datetime
import html

_last_times = None


class _MemoryStatus(ctypes.Structure):
    _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong)] + [
        (name, ctypes.c_ulonglong) for name in ('total', 'free', 'totalPage', 'freePage', 'totalVirtual', 'freeVirtual', 'extended')]


class _PowerStatus(ctypes.Structure):
    _fields_ = [('ac', ctypes.c_ubyte), ('flag', ctypes.c_ubyte), ('percent', ctypes.c_ubyte), ('saver', ctypes.c_ubyte), ('left', ctypes.c_ulong), ('full', ctypes.c_ulong)]


def battery():
    """Charge de la batterie, ou None sur un PC sans batterie."""
    status = _PowerStatus()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)) or status.flag & 128 or status.percent > 100:
        return None
    return {'percent': status.percent, 'plugged': status.ac == 1}


class _SessionInfo(ctypes.Structure):
    _fields_ = [('state', ctypes.c_int), ('id', ctypes.c_ulong), ('traffic', ctypes.c_ulong * 6),
                ('station', ctypes.c_wchar * 32), ('domain', ctypes.c_wchar * 17), ('user', ctypes.c_wchar * 21)] + [
        (name, ctypes.c_longlong) for name in ('connected', 'disconnected', 'lastInput', 'logon', 'now')]


def _logon_time():
    wts = ctypes.windll.wtsapi32
    data, size = ctypes.c_void_p(), ctypes.c_ulong()
    if not wts.WTSQuerySessionInformationW(None, ctypes.c_ulong(0xFFFFFFFF), 24, ctypes.byref(data), ctypes.byref(size)):
        return None
    try:
        if size.value < ctypes.sizeof(_SessionInfo):
            return None
        ticks = ctypes.cast(data, ctypes.POINTER(_SessionInfo)).contents.logon
    finally:
        wts.WTSFreeMemory(data)
    if ticks <= 0:
        return None
    return datetime.datetime(1601, 1, 1, tzinfo=datetime.timezone.utc) + datetime.timedelta(microseconds=ticks // 10)


def session_started_at():
    """Ouverture de la session Windows : après un redémarrage ou un arrêt, elle est plus récente. None si inconnue."""
    now = datetime.datetime.now(datetime.timezone.utc)
    try:
        found = _logon_time()
        if found and found <= now:
            return found
        ticks = ctypes.windll.kernel32.GetTickCount64
        ticks.restype = ctypes.c_ulonglong
        return now - datetime.timedelta(milliseconds=ticks())
    except (OSError, AttributeError, ValueError, OverflowError):
        return None


def memory():
    status = _MemoryStatus()
    status.dwLength = ctypes.sizeof(_MemoryStatus)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return {'percent': status.dwMemoryLoad, 'total': status.total, 'free': status.free}


def live():
    """Processeur depuis le dernier appel, mémoire et batterie. Très léger : trois appels à Windows."""
    global _last_times
    kernel32 = ctypes.windll.kernel32
    idle, kernel, user = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
    kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    now = (idle.value, kernel.value + user.value)  # le temps « kernel » contient le temps libre
    cpu = None
    if _last_times:
        total = now[1] - _last_times[1]
        if total > 0:
            cpu = max(0, min(100, round(100 * (1 - (now[0] - _last_times[0]) / total))))
    _last_times = now
    ram = memory()
    return {'cpu': cpu, 'ram': ram['percent'], 'ramUsed': ram['total'] - ram['free'], 'ramTotal': ram['total'], 'battery': battery()}


def report_html(sections):
    """Rapport lisible par n'importe quel navigateur, sans nom de personne ni nom de PC."""
    text = lambda v: html.escape(str(v or ''))
    body = []
    for section in sections if isinstance(sections, list) else []:
        rows = ''.join('<tr><th>{}</th><td>{}</td></tr>'.format(text(r[0]), text(r[1])) for r in section.get('rows') or [])
        if rows:
            body.append('<h2>{}</h2><table>{}</table>'.format(text(section.get('title')), rows))
    return '''<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Rapport OptiPC</title>
<style>
body{font:15px/1.5 "Segoe UI",Arial,sans-serif;color:#16202e;background:#fff;max-width:760px;margin:0 auto;padding:32px 20px}
h1{font-size:26px;margin:0}h2{font-size:17px;margin:28px 0 6px}p{color:#526074;margin:4px 0}
table{width:100%;border-collapse:collapse}th,td{text-align:left;vertical-align:top;padding:8px 0;border-bottom:1px solid #dde3ec;overflow-wrap:anywhere}
th{width:38%;padding-right:16px;font-weight:600}tr{break-inside:avoid}
</style></head><body><h1>Rapport OptiPC</h1><p>''' + datetime.datetime.now().strftime('%d/%m/%Y à %H:%M') + '</p>' + ''.join(body) + '</body></html>'
