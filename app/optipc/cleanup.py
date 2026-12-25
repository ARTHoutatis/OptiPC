"""Nettoyage des catégories utilisateur (sans droits administrateur)."""
import concurrent.futures
import errno
import os
import re
import stat as statmod
import sys
import tempfile
import time

from . import catalog

LOCAL = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
WINDIR = os.environ.get('SystemRoot') or os.environ.get('WINDIR') or r'C:\Windows'
PROGRAMDATA = os.environ.get('ProgramData') or r'C:\ProgramData'
TMP_DIR = tempfile.gettempdir()


def _is_link(path, st):
    if statmod.S_ISLNK(st.st_mode):
        return True
    try:
        return os.path.isjunction(path)
    except (OSError, AttributeError):
        return False


def _own_temp_top_dir():
    try:
        rel = os.path.relpath(os.path.dirname(os.path.abspath(sys.executable)), os.path.abspath(TMP_DIR))
        if not rel or rel == '.' or rel.startswith('..') or os.path.isabs(rel):
            return None
        parts = rel.split(os.sep)
        return parts[0].lower() if parts and parts[0] else None
    except (OSError, ValueError):
        return None


OWN_TEMP_TOP = _own_temp_top_dir()


def _is_own_temp_entry(name):
    lower = name.lower()
    if OWN_TEMP_TOP and lower == OWN_TEMP_TOP:
        return True
    if re.match(r'^ns[a-z0-9]{2,8}\.tmp$', name, re.IGNORECASE):
        return True
    try:
        full = os.path.join(TMP_DIR, name)
        if os.path.isdir(full) and os.path.exists(os.path.join(full, 'OptiPC.exe')):
            return True
    except OSError:
        pass
    return False


# --- Caches WebView2 -----------------------------------------------------------

CACHE_SUBPATHS = [
    ['Cache'],
    ['Code Cache'],
    ['GPUCache'],
    ['DawnCache'],
    ['GrShaderCache'],
    ['GraphiteDawnCache'],
    ['ShaderCache'],
    ['Service Worker', 'CacheStorage'],
    ['Service Worker', 'ScriptCache'],
]
SKIP_DIRS = {
    'cache',
    'cache_data',
    'code cache',
    'gpucache',
    'dawncache',
    'grshadercache',
    'graphitedawncache',
    'shadercache',
    'service worker',
    'node_modules',
}


def _is_dir_sync(path):
    try:
        return os.path.isdir(path)
    except OSError:
        return False


def _list_dirs_sync(path):
    out = []
    try:
        with os.scandir(path) as it:
            for entry in it:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        out.append(entry.name)
                except OSError:
                    continue
    except OSError:
        return []
    return out


def _add_cache_subdirs(out, base, subpaths):
    for sub in subpaths:
        directory = os.path.join(base, *sub)
        if _is_dir_sync(directory):
            out.add(directory)


def _scan_for_named_dir(root, target, depth, out):
    for name in _list_dirs_sync(root):
        full = os.path.join(root, name)
        if name.lower() == target:
            out.append(full)
            continue
        if depth > 0 and name != 'Packages' and name.lower() not in SKIP_DIRS:
            _scan_for_named_dir(full, target, depth - 1, out)


def _discover_webview2_cache_dirs():
    out = set()
    eb_dirs = []
    _scan_for_named_dir(LOCAL, 'ebwebview', 3, eb_dirs)
    packages = os.path.join(LOCAL, 'Packages')
    for pkg in _list_dirs_sync(packages):
        pkg_dir = os.path.join(packages, pkg)
        _scan_for_named_dir(os.path.join(pkg_dir, 'LocalState'), 'ebwebview', 3, eb_dirs)
        _scan_for_named_dir(os.path.join(pkg_dir, 'LocalCache'), 'ebwebview', 3, eb_dirs)
    for eb in eb_dirs:
        _add_cache_subdirs(out, eb, CACHE_SUBPATHS)
        for prof in _list_dirs_sync(eb):
            if prof.lower() in SKIP_DIRS:
                continue
            _add_cache_subdirs(out, os.path.join(eb, prof), CACHE_SUBPATHS)
    return list(out)


_cached_webview2_dirs = None


def _webview2_dir_rules():
    global _cached_webview2_dirs
    if _cached_webview2_dirs is None:
        _cached_webview2_dirs = _discover_webview2_cache_dirs()
    return [{'kind': 'contents', 'dir': d} for d in _cached_webview2_dirs]


# --- Navigateurs ---------------------------------------------------------------

CHROMIUM_DIRS = [
    ('Google', 'Chrome', 'User Data'),
    ('Microsoft', 'Edge', 'User Data'),
    ('BraveSoftware', 'Brave-Browser', 'User Data'),
    ('Vivaldi', 'User Data'),
    ('Opera Software', 'Opera Stable'),
    ('Opera Software', 'Opera GX Stable'),
]
BROWSER_CACHES = [['Cache'], ['Code Cache'], ['GPUCache']]


def _browser_rules():
    """Caches seulement : ni cookies, ni mots de passe, ni données de sites."""
    dirs = set()
    for parts in CHROMIUM_DIRS:
        base = os.path.join(LOCAL, *parts)
        _add_cache_subdirs(dirs, base, BROWSER_CACHES)
        for profile in _list_dirs_sync(base):
            if profile == 'Default' or profile.startswith(('Profile ', 'Guest Profile')):
                _add_cache_subdirs(dirs, os.path.join(base, profile), BROWSER_CACHES)
    firefox = os.path.join(LOCAL, 'Mozilla', 'Firefox', 'Profiles')
    for profile in _list_dirs_sync(firefox):
        _add_cache_subdirs(dirs, os.path.join(firefox, profile), [['cache2'], ['startupCache']])
    return [{'kind': 'contents', 'dir': d} for d in sorted(dirs)]


def _roots():
    return {
        'browser-cache': _browser_rules(),
        'temp-user': [{'kind': 'contents', 'dir': TMP_DIR, 'excludeOwn': True}],
        'webview2-cache': _webview2_dir_rules(),
        'temp-windows': [{'kind': 'contents', 'dir': os.path.join(WINDIR, 'Temp')}],
        'thumbnails': [
            {
                'kind': 'pattern',
                'dir': os.path.join(LOCAL, 'Microsoft', 'Windows', 'Explorer'),
                'filter': re.compile(r'^(thumbcache|iconcache).*\.db$', re.IGNORECASE),
            },
        ],
        'reports-user': [
            {'kind': 'contents', 'dir': os.path.join(LOCAL, 'Microsoft', 'Windows', 'WER', 'ReportArchive')},
            {'kind': 'contents', 'dir': os.path.join(LOCAL, 'Microsoft', 'Windows', 'WER', 'ReportQueue')},
            {'kind': 'contents', 'dir': os.path.join(LOCAL, 'Microsoft', 'Windows', 'WER', 'Temp')},
            {'kind': 'contents', 'dir': os.path.join(LOCAL, 'CrashDumps')},
        ],
        'system-reports': [
            {'kind': 'contents', 'dir': os.path.join(PROGRAMDATA, 'Microsoft', 'Windows', 'WER', 'ReportArchive')},
            {'kind': 'contents', 'dir': os.path.join(PROGRAMDATA, 'Microsoft', 'Windows', 'WER', 'ReportQueue')},
            {'kind': 'contents', 'dir': os.path.join(PROGRAMDATA, 'Microsoft', 'Windows', 'WER', 'Temp')},
            {'kind': 'contents', 'dir': os.path.join(WINDIR, 'Minidump')},
            {'kind': 'contents', 'dir': os.path.join(WINDIR, 'LiveKernelReports')},
            {'kind': 'file', 'file': os.path.join(WINDIR, 'MEMORY.DMP')},
        ],
        'update-cache': [
            {'kind': 'contents', 'dir': os.path.join(WINDIR, 'SoftwareDistribution', 'Download')},
            {'kind': 'contents', 'dir': os.path.join(WINDIR, 'SoftwareDistribution', 'DeliveryOptimization')},
            {
                'kind': 'contents',
                'dir': os.path.join(
                    WINDIR,
                    'ServiceProfiles',
                    'NetworkService',
                    'AppData',
                    'Local',
                    'Microsoft',
                    'Windows',
                    'DeliveryOptimization',
                    'Cache',
                ),
            },
            {'kind': 'contents', 'dir': os.path.join(PROGRAMDATA, 'Microsoft', 'Network', 'Downloader')},
        ],
    }


def _is_missing(exc):
    return isinstance(exc, FileNotFoundError) or getattr(exc, 'errno', None) == errno.ENOENT


# --- Mesure --------------------------------------------------------------------

def _measure_entry(top, acc):
    stack = [top]
    while stack:
        path = stack.pop()
        try:
            st = os.lstat(path)
        except OSError as exc:
            if not _is_missing(exc):
                acc['errors'] += 1
            continue
        if _is_link(path, st):
            continue
        if statmod.S_ISDIR(st.st_mode):
            try:
                with os.scandir(path) as it:
                    for entry in it:
                        stack.append(entry.path)
            except OSError as exc:
                if not _is_missing(exc):
                    acc['errors'] += 1
            continue
        acc['bytes'] += st.st_size
        acc['files'] += 1


def _measure_rule(rule, acc):
    if rule['kind'] == 'file':
        try:
            st = os.lstat(rule['file'])
            if not _is_link(rule['file'], st) and statmod.S_ISREG(st.st_mode):
                acc['bytes'] += st.st_size
                acc['files'] += 1
        except OSError as exc:
            if not _is_missing(exc):
                acc['errors'] += 1
        return
    if rule['kind'] == 'pattern':
        try:
            names = os.listdir(rule['dir'])
        except OSError as exc:
            if not _is_missing(exc):
                acc['errors'] += 1
            return
        for name in names:
            if not rule['filter'].search(name):
                continue
            full = os.path.join(rule['dir'], name)
            try:
                st = os.lstat(full)
                if not _is_link(full, st) and statmod.S_ISREG(st.st_mode):
                    acc['bytes'] += st.st_size
                    acc['files'] += 1
            except OSError as exc:
                if not _is_missing(exc):
                    acc['errors'] += 1
        return
    try:
        names = os.listdir(rule['dir'])
    except OSError as exc:
        if not _is_missing(exc):
            acc['errors'] += 1
        return
    for name in names:
        if rule.get('excludeOwn') and _is_own_temp_entry(name):
            continue
        _measure_entry(os.path.join(rule['dir'], name), acc)


def scan_user_category(cat_id):
    acc = {'bytes': 0, 'files': 0, 'errors': 0}
    for rule in _roots()[cat_id]:
        _measure_rule(rule, acc)
    return {'id': cat_id, 'bytes': acc['bytes'], 'files': acc['files'], 'accessible': acc['errors'] == 0}


def scan_local_categories():
    ids = [c['id'] for c in catalog.categories() if not c['admin'] and not c.get('manual')]
    admin_ids = [c['id'] for c in catalog.categories() if c['admin']]
    all_ids = ids + admin_ids
    result = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, max(1, len(all_ids)))) as pool:
        for r in pool.map(scan_user_category, all_ids):
            result[r['id']] = r
    return result


# --- Nettoyage -----------------------------------------------------------------

def _remove_link(path):
    try:
        st = os.lstat(path)
        if not statmod.S_ISDIR(st.st_mode):
            os.unlink(path)
            return
    except OSError:
        pass
    try:
        os.rmdir(path)
    except OSError as exc:
        if exc.errno in (errno.ENOTDIR, errno.EINVAL):
            os.unlink(path)
        else:
            raise


def _remove_entry(path, out):
    try:
        st = os.lstat(path)
    except OSError as exc:
        if not _is_missing(exc):
            out['filesFailed'] += 1
        return
    if _is_link(path, st):
        try:
            _remove_link(path)
        except OSError as exc:
            if not _is_missing(exc):
                out['filesFailed'] += 1
        return
    if statmod.S_ISDIR(st.st_mode):
        try:
            names = os.listdir(path)
        except OSError as exc:
            if not _is_missing(exc):
                out['filesFailed'] += 1
            return
        for name in names:
            _remove_entry(os.path.join(path, name), out)
        try:
            os.rmdir(path)
        except OSError as exc:
            if not _is_missing(exc):
                out['filesFailed'] += 1
        return
    try:
        os.unlink(path)
        out['freedBytes'] += st.st_size
        out['filesDeleted'] += 1
    except OSError as exc:
        if not _is_missing(exc):
            out['filesFailed'] += 1
    # Un appel par fichier : la progression suit le vrai travail, même dans un gros dossier.
    if out.get('tick'):
        out['tick']()


def clean_user_category(cat_id, on_progress=None):
    out = {'freedBytes': 0, 'filesDeleted': 0, 'filesFailed': 0}
    try:
        pre = scan_user_category(cat_id)
        total = pre['files']
    except Exception:
        total = 0
    current = 0
    last_emit = 0

    def tick(n=1):
        nonlocal current, last_emit
        current += n
        if not on_progress:
            return
        now = time.time()
        if now - last_emit >= 0.25:
            last_emit = now
            on_progress(current, max(total, current))

    out['tick'] = tick
    for rule in _roots()[cat_id]:
        if rule['kind'] == 'file':
            try:
                st = os.lstat(rule['file'])
                if not _is_link(rule['file'], st) and statmod.S_ISREG(st.st_mode):
                    _remove_entry(rule['file'], out)
            except OSError:
                pass
            continue
        if rule['kind'] == 'pattern':
            try:
                names = os.listdir(rule['dir'])
            except OSError:
                continue
            for name in names:
                if not rule['filter'].search(name):
                    continue
                full = os.path.join(rule['dir'], name)
                try:
                    st = os.lstat(full)
                    if _is_link(full, st) or not statmod.S_ISREG(st.st_mode):
                        continue
                    _remove_entry(full, out)
                except OSError:
                    pass
            continue
        try:
            names = os.listdir(rule['dir'])
        except OSError:
            continue
        for name in names:
            if rule.get('excludeOwn') and _is_own_temp_entry(name):
                continue
            _remove_entry(os.path.join(rule['dir'], name), out)
    del out['tick']
    if on_progress:
        on_progress(max(current, total), max(total, current))
    return out
