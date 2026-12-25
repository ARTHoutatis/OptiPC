"""Backend : analyse, plans d'optimisation, mises à jour et API pour l'interface."""
import concurrent.futures
import json
import os
import secrets
import threading
import time
import webbrowser
from datetime import datetime, timezone

from . import bigfiles, catalog, disk, display, downloads, machine, processes, style, vcredist
from .admin import run_admin_tasks
from .cleanup import clean_user_category, scan_local_categories, scan_user_category
from .ps import (
    parse_json_loose,
    run_exe,
    run_powershell_file,
)
from .state import (
    add_history_entry,
    clear_history,
    load_hardware_cache,
    load_scan_cache,
    load_state,
    load_updates_cache,
    save_hardware_cache,
    save_scan_cache,
    save_updates_cache,
)
from .tweaks import run_user_tweak_part, set_storage_sense_value, set_user_startup_app

APP_VERSION = '2.1.0'

APP_DIR = ''
USER_DATA_DIR = ''
WINDOW = None

_cached_scan = None
_busy = False
_busy_lock = threading.Lock()
_scan_lock = threading.Lock()
_changes = 0  # compte les modifications : une analyse commencée avant l'une d'elles est périmée
_full_next = False
FULL_SCAN_HOURS = 24


def configure(app_dir, user_data_dir):
    global APP_DIR, USER_DATA_DIR
    APP_DIR = app_dir
    USER_DATA_DIR = user_data_dir
    style.configure(app_dir, user_data_dir)


def resources_dir():
    return os.path.join(APP_DIR, 'resources')


def runtime_dir():
    return os.path.join(USER_DATA_DIR, 'runtime')


def _iso(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def iso_now():
    return _iso(datetime.now(timezone.utc))


def emit_progress(ev):
    win = WINDOW
    if not win:
        return
    try:
        win.evaluate_js('window.__optipcProgress && window.__optipcProgress({})'.format(json.dumps(ev, ensure_ascii=False)))
    except Exception:
        pass


# --- Analyse -------------------------------------------------------------------

def _last_scan():
    return _cached_scan or load_scan_cache(USER_DATA_DIR)


def _changed():
    global _changes
    _changes += 1


def _needs_full_scan(before):
    """Le modèle, la mémoire ou la carte graphique ne changent pas en cours de session : relus une fois par jour."""
    if not before or _full_next or before.get('fullVersion') != APP_VERSION:
        return True
    full_at = before.get('fullAt')
    if not full_at or _hours_between(full_at, iso_now()) >= FULL_SCAN_HOURS:
        return True
    started = machine.session_started_at()
    return bool(started and started > datetime.fromisoformat(full_at.replace('Z', '+00:00')))


def _run_probe(before):
    args = [] if before is None else ['-Quick'] + (['-Laptop'] if before.get('battery') else [])
    res = run_powershell_file(os.path.join(resources_dir(), 'scan.ps1'), args, 180000)
    if res['timedOut']:
        raise RuntimeError("L'analyse système a pris trop de temps.")
    if res['code'] != 0:
        raise RuntimeError("L'analyse système a échoué.")
    probe = parse_json_loose(res['stdout'])
    if not isinstance(probe, dict) or not probe.get('os') or not probe.get('disk'):
        raise RuntimeError("L'analyse système a renvoyé une réponse illisible.")
    if before is not None:
        for key in ('device', 'compact', 'trim', 'gpu', 'bios'):
            probe[key] = before[key]
        probe['os']['caption'] = before['os'].get('caption')
    return probe


def _read_category(cid):
    if cid == 'recycle-bin':
        return disk.recycle_bin()
    if cid == 'downloads':
        return downloads.scan()
    return scan_user_category(cid)


def do_scan():
    global _cached_scan, _full_next
    with _scan_lock:
        t0 = time.time()
        changes = _changes
        before = _last_scan()
        full = _needs_full_scan(before)
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            probe_future = pool.submit(_run_probe, None if full else before)
            local_future = pool.submit(scan_local_categories)
            zip_future = pool.submit(disk.compression, os.environ.get('SystemDrive') or 'C:')
            probe = probe_future.result()
            local_cats = local_future.result()
            compressed = zip_future.result()
        if changes != _changes and _cached_scan:
            # Un réglage a changé pendant la lecture : ce qui vient d'être lu est déjà périmé.
            return dict(attach_history(_cached_scan), stale=True)

        scan = dict(probe)
        scan['disk'].update(compressed)
        scan['tweaks'] = probe.get('tweaks') or {}
        scan['startup'] = probe.get('startup') or {'total': 0, 'enabled': 0, 'candidates': [], 'candidatesEnabled': 0}
        scan['categories'] = [
            local_cats.get(c['id']) or (_read_category(c['id']) if c.get('manual') else {'id': c['id'], 'bytes': 0, 'files': 0, 'accessible': False})
            for c in catalog.categories()
        ]
        scan['display'] = display.info()
        scan['scannedAt'] = iso_now()
        scan['scanMs'] = int((time.time() - t0) * 1000)
        scan['fullAt'] = scan['scannedAt'] if full else before['fullAt']
        scan['fullVersion'] = APP_VERSION
        if full:
            _full_next = False
        _cached_scan = attach_history(scan)
        save_scan_cache(USER_DATA_DIR, _cached_scan)
        return _cached_scan


def _set_startup_candidates(scan, off):
    names = {c.get('name') for c in scan['startup'].get('candidates') or []}
    for app in scan['startup'].get('apps') or []:
        if app.get('name') in names:
            app['enabled'] = not off


def scan_after(steps):
    """Dernière analyse, corrigée avec ce qui vient d'être fait : l'interface répond tout de suite.
    Une vraie analyse suit en arrière-plan et confirme."""
    global _cached_scan, _full_next
    before = _last_scan()
    if not before:
        return do_scan()
    scan = json.loads(json.dumps(before))
    task_category = {task: cid for cid, task in catalog.category_to_admin_task().items()}
    refresh = set()
    for step in steps:
        sid, on = step['id'], step.get('on')
        if step['status'] != 'done':
            continue
        if sid == 'storage-sense':
            scan['storageSense']['enabled'] = on
        elif catalog.tweak_by_id(sid):
            scan['tweaks'][sid] = 'on' if on else 'off'
            if sid == 'startup':
                _set_startup_candidates(scan, on)
        elif sid == 'trim-enable':
            scan['trim']['enabled'] = True
        elif sid == 'compact-os-never':
            scan['compact']['state'] = 'not_compact'
        elif sid == 'hibernate-on':
            (scan.get('risks') or {})['hibernateOff'] = False
        elif sid == 'power-balanced':
            (scan.get('power') or {})['planHigh'] = False
        elif sid == 'uncompress-drive':
            scan['disk'].update(disk.compression(scan['disk']['drive']))
        elif sid == 'install-vcredist':
            scan['vcredist'] = vcredist.installed()
        else:
            refresh.add(task_category.get(sid, sid))
        if step['kind'] == 'admin':
            _full_next = True
    if 'downloads' in refresh:
        refresh.add('recycle-bin')
    scan['categories'] = [_read_category(c['id']) if c['id'] in refresh else c for c in scan['categories']]
    scan['disk'].update(disk.usage(scan['disk']['drive']) or {})
    _cached_scan = attach_history(scan)
    save_scan_cache(USER_DATA_DIR, _cached_scan)
    return _cached_scan


def _reboot_needed(waiting):
    if not waiting['ids']:
        return False
    started = machine.session_started_at()
    return not started or _iso(started) < waiting['at']


def attach_history(scan):
    state = load_state(USER_DATA_DIR)
    result = dict(scan)
    result['history'] = state['history']
    result['stats'] = catalog.compute_stats(state['history'])
    result['lastDone'] = state['lastDone']
    result['upgraded'] = state['upgraded']
    # La date de dernière optimisation reste connue même si l'historique a été effacé.
    if not result['stats']['lastRunAt']:
        result['stats']['lastRunAt'] = max((d['at'] for k, d in state['lastDone'].items() if d.get('on') is not False and not k.startswith('style-')), default=None)
    result['rebootNeeded'] = _reboot_needed(state['reboot'])
    result['score'] = catalog.compute_score(result)
    return result


# --- Nettoyages en option (toujours confirmés dans l'interface) -------------------

def _empty_recycle_bin():
    res = run_powershell_file(os.path.join(resources_dir(), 'recycle-clear.ps1'), [], 120000)
    parsed = parse_json_loose(res['stdout'])
    if not isinstance(parsed, dict):
        raise RuntimeError('La corbeille ne répond pas.')
    if not parsed.get('ok'):
        raise RuntimeError(parsed.get('error') or 'Impossible de vider la corbeille.')
    deleted = max(0, (parsed.get('itemsBefore') or 0) - (parsed.get('itemsAfter') or 0))
    return max(0, parsed.get('freedBytes') or 0), deleted, None if deleted else 'La corbeille est déjà vide.'


def _count(n, noun):
    return '{} {}{}'.format(n, noun, 's' if n > 1 else '')


def _skipped(n):
    return '{} fichiers utilisés, laissés en place.'.format(n) if n > 1 else '1 fichier utilisé, laissé en place.'


def _recycle_downloads(names, on_progress):
    out = downloads.recycle_old(names, on_progress)
    if out['moved'] == 0:
        return 0, 0, "Windows n'a pas pu les déplacer." if out['failed'] else 'Rien à ranger.'
    message = _count(out['moved'], 'élément') + ' à la corbeille. La place sera libérée quand vous la viderez.'
    if out['failed']:
        message += ' ' + _skipped(out['failed'])
    return 0, out['moved'], message


# --- Exécution d'un plan -------------------------------------------------------

def _admin_done_message(task, r):
    if task == 'check-disk':
        parts = []
        if r.get('chkdskCode') == 0:
            parts.append('Aucune erreur disque détectée (chkdsk).')
        elif r.get('chkdskCode') == 1:
            parts.append('Des erreurs disque ont été trouvées ou corrigées (chkdsk).')
        if r.get('smartOk') is True:
            parts.append('Disque en bonne santé (SMART).')
        elif r.get('smartOk') is False:
            parts.append('Alerte SMART : le disque signale un problème.')
        if isinstance(r.get('wear'), (int, float)):
            parts.append('Usure {} %.'.format(_num_text(r.get('wear'))))
        if isinstance(r.get('temperature'), (int, float)):
            parts.append('Température du disque : {} °C.'.format(_num_text(r.get('temperature'))))
        return ' '.join(parts)
    if task == 'uncompress-drive':
        return "Le disque n'est plus compressé."
    if r.get('reboot'):
        return 'Terminé. Un redémarrage est conseillé.'
    if task.startswith('clean-') and (r.get('files') or 0) == 0:
        return 'Rien à supprimer.'
    if task.startswith('clean-') and (r.get('failed') or 0) > 0:
        return _skipped(r.get('failed'))
    return None


def _num_text(value):
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _admin_fail_message(task, r):
    code = ' (code {})'.format(r.get('code')) if isinstance(r.get('code'), (int, float)) and r.get('code') >= 0 else ''
    if task == 'check-disk':
        if r.get('smartOk') is False:
            return 'Alerte SMART : le disque signale un problème. Sauvegardez vos fichiers importants.'
        return 'Le contrôle du disque a échoué{}.'.format(code)
    if task == 'uncompress-drive':
        if r.get('message') == 'space':
            return "Pas assez de place libre : faites d'abord un nettoyage, puis réessayez."
        if r.get('message') == 'time':
            return "Pas encore fini. Relancez pour continuer là où ça s'est arrêté."
        return 'La décompression a échoué. Vos fichiers sont intacts.'
    return 'La tâche a échoué{}.'.format(code)


def sanitize_plan(raw):
    r = raw if isinstance(raw, dict) else {}
    cat_ids = {c['id'] for c in catalog.categories()}
    task_ids = set(catalog.admin_tasks().keys())
    categories = []
    raw_cats = r.get('categories')
    if isinstance(raw_cats, list):
        for c in raw_cats:
            if isinstance(c, str) and c in cat_ids and c not in categories:
                categories.append(c)
    admin_tasks = []
    raw_tasks = r.get('adminTasks')
    if isinstance(raw_tasks, list):
        for t in raw_tasks:
            if isinstance(t, str) and t in task_ids and t not in admin_tasks:
                admin_tasks.append(t)
    tweaks = []
    raw_tweaks = r.get('tweaks')
    if isinstance(raw_tweaks, list):
        for t in raw_tweaks:
            obj = t if isinstance(t, dict) else {}
            tid = obj.get('id')
            definition = catalog.tweak_by_id(tid) if isinstance(tid, str) else None
            if definition and definition.get('manual') and obj.get('on') is True:
                continue  # réglage protégé par Windows : l'interface ouvre la page de Windows
            if definition and not any(x['id'] == tid for x in tweaks):
                tweaks.append({'id': tid, 'on': obj.get('on') is True})
    plan = {'kind': 'custom', 'categories': categories, 'adminTasks': admin_tasks, 'tweaks': tweaks}
    if isinstance(r.get('files'), list):
        plan['files'] = [f for f in r['files'] if isinstance(f, str)]
    if isinstance(r.get('storageSense'), bool):
        plan['storageSense'] = r['storageSense']
    return plan


def execute_plan(plan, emit):
    _changed()
    started_at = iso_now()
    run_id = '{}-{}'.format(int(time.time() * 1000), secrets.token_hex(3))
    steps = []
    cat_to_admin = catalog.category_to_admin_task()
    tweaks_by_id = {t['id']: t for t in catalog.tweaks()}

    # 1. Catégories utilisateur (sans élévation)
    for cid in plan['categories']:
        if cat_to_admin.get(cid):
            continue
        definition = catalog.category_by_id(cid)
        label = definition['name']
        emit({'id': cid, 'label': label, 'status': 'start', 'message': 'Analyse des fichiers…'})
        try:
            progress_state = {'current': 0}

            def on_progress(current, total):
                if current != progress_state['current']:
                    progress_state['current'] = current
                    ev = {'id': cid, 'label': label, 'status': 'progress'}
                    if total > 0:
                        ev['current'] = current
                        ev['total'] = total
                        ev['percent'] = min(100, round((100 * current) / total))
                        ev['message'] = 'Suppression des fichiers… {} / {}'.format(min(current, total), total)
                    else:
                        ev['message'] = 'Suppression des fichiers…'
                    emit(ev)

            if cid == 'recycle-bin':
                freed, files_deleted, message = _empty_recycle_bin()
            elif cid == 'downloads':
                freed, files_deleted, message = _recycle_downloads(plan.get('files'), on_progress)
            else:
                outcome = clean_user_category(cid, on_progress)
                files_deleted = outcome['filesDeleted']
                freed = outcome['freedBytes']
                message = None
                if files_deleted == 0 and outcome['filesFailed'] == 0:
                    message = 'Rien à supprimer.'
                elif files_deleted == 0:
                    message = 'Fichiers utilisés par Windows : rien n’a pu être supprimé.'
                elif outcome['filesFailed'] > 0:
                    message = _skipped(outcome['filesFailed'])
            step = {'id': cid, 'kind': 'clean', 'label': label, 'status': 'done', 'freedBytes': freed, 'filesDeleted': files_deleted}
            if message is not None:
                step['message'] = message
            steps.append(step)
            ev = {'id': cid, 'label': label, 'status': 'done', 'freedBytes': freed}
            if message is not None:
                ev['message'] = message
            emit(ev)
        except Exception as exc:
            msg = str(exc)
            steps.append({'id': cid, 'kind': 'clean', 'label': label, 'status': 'error', 'freedBytes': 0, 'message': msg})
            emit({'id': cid, 'label': label, 'status': 'error', 'message': msg})

    # 2. Storage Sense
    if plan.get('storageSense') is not None:
        cid = 'storage-sense'
        label = 'Nettoyage automatique de Windows'
        enabled = plan['storageSense'] is True
        emit({'id': cid, 'label': label, 'status': 'start', 'message': 'Activation…' if enabled else 'Désactivation…'})
        ok = set_storage_sense_value(enabled)
        if ok:
            message = 'Nettoyage automatique activé.' if enabled else 'Nettoyage automatique désactivé.'
            steps.append({'id': cid, 'kind': 'tweak', 'label': label, 'status': 'done', 'freedBytes': 0, 'message': message, 'on': enabled})
            emit({'id': cid, 'label': label, 'status': 'done', 'message': message})
        else:
            msg = 'Windows a refusé la modification du réglage.'
            steps.append({'id': cid, 'kind': 'tweak', 'label': label, 'status': 'error', 'freedBytes': 0, 'message': msg})
            emit({'id': cid, 'label': label, 'status': 'error', 'message': msg})

    # 3. Réglages sans droits administrateur
    admin_tweaks = []
    for ta in plan['tweaks']:
        definition = tweaks_by_id.get(ta['id'])
        if not definition:
            continue
        if definition.get('admin'):
            admin_tweaks.append(ta)
            continue
        emit({'id': ta['id'], 'label': definition['name'], 'status': 'start', 'message': 'Application du réglage…' if ta['on'] else 'Annulation du réglage…'})
        r = run_user_tweak_part(ta['id'], ta['on'])
        if r.get('ok'):
            base = definition['appliedText'] if ta['on'] else definition['undoText']
            reboot = bool(definition.get('reboot')) or r.get('reboot') is True
            message = base + ' Redémarrage nécessaire.' if reboot else base
            step = {'id': ta['id'], 'kind': 'tweak', 'label': definition['name'], 'status': 'done', 'freedBytes': 0, 'message': message, 'on': ta['on']}
            if reboot:
                step['reboot'] = True
            steps.append(step)
            emit({'id': ta['id'], 'label': definition['name'], 'status': 'done', 'message': message})
        else:
            msg = r.get('error') or "Le réglage n'a pas pu être appliqué."
            steps.append({'id': ta['id'], 'kind': 'tweak', 'label': definition['name'], 'status': 'error', 'freedBytes': 0, 'message': msg})
            emit({'id': ta['id'], 'label': definition['name'], 'status': 'error', 'message': msg})

    # 4. Tâches administrateur et réglages administrateur : une seule fenêtre UAC
    tasks = []
    for cid in plan['categories']:
        t = cat_to_admin.get(cid)
        if t and t not in tasks:
            tasks.append(t)
    for t in plan['adminTasks']:
        if t not in tasks:
            tasks.append(t)

    cancelled_any = False
    if tasks or admin_tweaks:
        helper_path = os.path.join(resources_dir(), 'admin-helper.ps1')
        outcome = run_admin_tasks(tasks, admin_tweaks, runtime_dir(), helper_path, emit)
        if outcome.get('cancelled'):
            cancelled_any = True
            for t in tasks:
                label = catalog.admin_tasks()[t]['name']
                steps.append({'id': t, 'kind': 'admin', 'label': label, 'status': 'cancelled', 'freedBytes': 0, 'message': 'Refusé dans la fenêtre de Windows.'})
                emit({'id': t, 'label': label, 'status': 'cancelled', 'message': 'Refusé dans la fenêtre de Windows.'})
            for ta in admin_tweaks:
                label = tweaks_by_id[ta['id']]['name']
                steps.append({'id': ta['id'], 'kind': 'tweak', 'label': label, 'status': 'cancelled', 'freedBytes': 0, 'message': 'Refusé dans la fenêtre de Windows.'})
                emit({'id': ta['id'], 'label': label, 'status': 'cancelled', 'message': 'Refusé dans la fenêtre de Windows.'})
        else:
            if outcome.get('error'):
                emit({'status': 'info', 'message': outcome['error']})
            results = outcome.get('results', [])
            for t in tasks:
                label = catalog.admin_tasks()[t]['name']
                r = next((x for x in results if x.get('task') == t), None)
                if not r:
                    msg = outcome.get('error') or "La tâche n'a pas été exécutée."
                    steps.append({'id': t, 'kind': 'admin', 'label': label, 'status': 'error', 'freedBytes': 0, 'message': msg})
                    emit({'id': t, 'label': label, 'status': 'error', 'message': msg})
                    continue
                if r.get('ok'):
                    freed = max(0, r.get('freedBytes') or 0)
                    message = _admin_done_message(t, r)
                    step = {'id': t, 'kind': 'admin', 'label': label, 'status': 'done', 'freedBytes': freed}
                    if r.get('files') is not None:
                        step['filesDeleted'] = r.get('files')
                    if message is not None:
                        step['message'] = message
                    if r.get('reboot'):
                        step['reboot'] = True
                    steps.append(step)
                    ev = {'id': t, 'label': label, 'status': 'done', 'freedBytes': freed}
                    if message is not None:
                        ev['message'] = message
                    emit(ev)
                else:
                    msg = _admin_fail_message(t, r)
                    steps.append({'id': t, 'kind': 'admin', 'label': label, 'status': 'error', 'freedBytes': 0, 'message': msg})
                    emit({'id': t, 'label': label, 'status': 'error', 'message': msg})
            for ta in admin_tweaks:
                definition = tweaks_by_id[ta['id']]
                label = definition['name']
                r = next((x for x in results if x.get('task') == ta['id']), None)
                if not r:
                    msg = outcome.get('error') or "Le réglage n'a pas été exécuté."
                    steps.append({'id': ta['id'], 'kind': 'tweak', 'label': label, 'status': 'error', 'freedBytes': 0, 'message': msg})
                    emit({'id': ta['id'], 'label': label, 'status': 'error', 'message': msg})
                    continue
                if not r.get('ok'):
                    code = ' (code {})'.format(r.get('code')) if isinstance(r.get('code'), (int, float)) and r.get('code') >= 0 else ''
                    msg = 'Windows a refusé la modification{}.'.format(code)
                    steps.append({'id': ta['id'], 'kind': 'tweak', 'label': label, 'status': 'error', 'freedBytes': 0, 'message': msg})
                    emit({'id': ta['id'], 'label': label, 'status': 'error', 'message': msg})
                    continue
                user_res = run_user_tweak_part(ta['id'], ta['on'])
                if not user_res.get('ok'):
                    msg = user_res.get('error') or "Le réglage n'a pas pu être appliqué."
                    steps.append({'id': ta['id'], 'kind': 'tweak', 'label': label, 'status': 'error', 'freedBytes': 0, 'message': msg})
                    emit({'id': ta['id'], 'label': label, 'status': 'error', 'message': msg})
                    continue
                base = definition['appliedText'] if ta['on'] else definition['undoText']
                reboot = bool(definition.get('reboot')) or r.get('reboot') is True
                message = base + ' Redémarrage nécessaire.' if reboot else base
                step = {'id': ta['id'], 'kind': 'tweak', 'label': label, 'status': 'done', 'freedBytes': max(0, r.get('freedBytes') or 0), 'message': message, 'on': ta['on']}
                if reboot:
                    step['reboot'] = True
                steps.append(step)
                emit({'id': ta['id'], 'label': label, 'status': 'done', 'message': message})

    finished_at = iso_now()
    freed_bytes = sum(s.get('freedBytes') or 0 for s in steps)
    entry = {
        'id': run_id,
        'title': catalog.plan_title(plan),
        'kind': plan['kind'],
        'startedAt': started_at,
        'finishedAt': finished_at,
        'freedBytes': freed_bytes,
        'steps': steps,
    }
    if cancelled_any or any(s['status'] == 'cancelled' for s in steps):
        entry['cancelled'] = True

    if any(s['status'] != 'cancelled' for s in steps):
        add_history_entry(USER_DATA_DIR, entry)
    _changed()
    return {'run': entry, 'scan': scan_after(steps)}


# --- Mises à jour Windows ------------------------------------------------------

def _hours_between(start, end):
    parse = lambda text: datetime.fromisoformat(text.replace('Z', '+00:00'))
    try:
        return (parse(end) - parse(start)).total_seconds() / 3600
    except (ValueError, TypeError, AttributeError):
        return 0


def _antivirus_waiting_since(pending, checked_at):
    """Date depuis laquelle la même mise à jour de l'antivirus attend."""
    titles = {p['title'] for p in pending if p['automatic']}
    if not titles:
        return None
    before = load_updates_cache(USER_DATA_DIR) or {}
    # Une version plus récente a remplacé l'ancienne : le délai repart de zéro.
    same = any(p.get('title') in titles for p in before.get('pending') or [])
    return (before.get('antivirusSince') if same else None) or checked_at


def check_updates():
    checked_at = iso_now()

    def failed(message):
        return {
            'ok': False,
            'error': message,
            'checkedAt': checked_at,
            'upToDate': None,
            'rebootRequired': False,
            'lastUpdate': None,
            'pending': [],
            'pendingDrivers': 0,
            'pendingFirmware': 0,
        }

    try:
        script = os.path.join(resources_dir(), 'updates.ps1')
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            vc_future = pool.submit(vcredist.latest_version)
            res = run_powershell_file(script, [], 150000)
            vc_latest = vc_future.result()
        if res['timedOut']:
            return failed('La recherche de mises à jour a pris trop de temps.')
        parsed = parse_json_loose(res['stdout'])
        if not isinstance(parsed, dict):
            return failed('Windows Update n’a pas répondu.')
        if not parsed.get('ok'):
            return failed(parsed.get('error') or 'La recherche de mises à jour a échoué.')
        raw_pending = parsed.get('pending')
        if raw_pending is None:
            raw_pending = []
        elif not isinstance(raw_pending, list):
            raw_pending = [raw_pending]
        pending = []
        for p in raw_pending:
            if isinstance(p, dict) and isinstance(p.get('title'), str) and p['title'].strip():
                pending.append({key: p.get(key) is True for key in ('driver', 'firmware', 'optional', 'automatic')} | {'title': p['title'].strip()})
        pending_firmware = sum(1 for p in pending if p['firmware'])
        pending_drivers = sum(1 for p in pending if p['driver'] and not p['firmware'])
        last_update = None
        lu = parsed.get('lastUpdate')
        if isinstance(lu, dict) and lu.get('id'):
            last_update = {'id': str(lu['id']), 'date': str(lu.get('date') or '')}
        # Windows installe seul les pilotes qu'il juge nécessaires et range les autres dans
        # « Mises à jour facultatives » : la page principale de Windows Update ne les montre pas.
        for p in pending:
            p['optional'] = p['optional'] or p['driver'] or p['firmware']
        # Les définitions de l'antivirus s'installent seules : elles ne comptent comme manquantes
        # que si elles attendent depuis plus d'un jour. Les facultatives ne comptent jamais.
        antivirus_since = _antivirus_waiting_since(pending, checked_at)
        antivirus_late = bool(antivirus_since) and _hours_between(antivirus_since, checked_at) >= 24
        required = [p for p in pending if not p['optional'] and (not p['automatic'] or antivirus_late)]
        reboot_required = parsed.get('rebootRequired') is True
        result = {
            'ok': True,
            'checkedAt': checked_at,
            'upToDate': not required and not reboot_required,
            'rebootRequired': reboot_required,
            'antivirusSince': antivirus_since,
            'vcLatest': vc_latest or (load_updates_cache(USER_DATA_DIR) or {}).get('vcLatest'),
            'antivirusLate': antivirus_late,
            'lastUpdate': last_update,
            'pending': pending,
            'pendingDrivers': pending_drivers,
            'pendingFirmware': pending_firmware,
        }
        save_updates_cache(USER_DATA_DIR, result)
        return result
    except Exception as exc:
        return failed(str(exc))


# --- Applis au démarrage --------------------------------------------------------

USER_SCOPES = ('user', 'folder')
MACHINE_SCOPES = ('machine', 'machine32', 'commonfolder')


def set_startup_app(scope, name, enabled):
    global _cached_scan
    scan = _last_scan()
    apps = ((scan or {}).get('startup') or {}).get('apps') or []
    app = next((a for a in apps if a.get('scope') == scope and a.get('name') == name), None)
    # Une protection peut être réactivée, jamais coupée.
    if not app or (app.get('protected') and not enabled):
        return {'ok': False, 'message': 'Cette appli ne peut pas être modifiée.'}
    step_id = 'app:{}:{}'.format(scope, name)
    started_at = iso_now()
    if scope in USER_SCOPES:
        result = set_user_startup_app(scope, name, enabled)
    elif scope in MACHINE_SCOPES:
        helper = os.path.join(resources_dir(), 'admin-helper.ps1')
        item = {'id': step_id, 'scope': scope, 'name': name, 'enabled': enabled}
        outcome = run_admin_tasks([], [], runtime_dir(), helper, emit_progress, [item])
        if outcome.get('cancelled'):
            return {'ok': False, 'message': "Rien n'a changé : l'accord de Windows a été refusé."}
        found = next((r for r in outcome.get('results', []) if r.get('task') == step_id), None)
        result = {'ok': bool(found and found.get('ok')), 'error': outcome.get('error')}
    else:
        result = {'ok': False}
    if not result.get('ok'):
        return {'ok': False, 'message': 'Windows a refusé la modification.'}
    label = '{} au démarrage : {}'.format(name, 'autorisé' if enabled else 'désactivé')
    add_history_entry(USER_DATA_DIR, {
        'id': '{}-{}'.format(int(time.time() * 1000), secrets.token_hex(3)),
        'title': label,
        'kind': 'custom',
        'startedAt': started_at,
        'finishedAt': iso_now(),
        'freedBytes': 0,
        'steps': [{'id': step_id, 'kind': 'tweak', 'label': label, 'status': 'done', 'freedBytes': 0, 'on': not enabled}],
    })
    _changed()
    app['enabled'] = enabled
    _cached_scan = attach_history(scan)
    save_scan_cache(USER_DATA_DIR, _cached_scan)
    return {'ok': True, 'scan': _cached_scan}


STYLE_LABELS = {
    'retrobar': 'Barre des tâches XP',
    'wallpaper': "Fond d'écran",
    'icons': 'Icônes du bureau',
    'arrows': 'Raccourcis sans flèche',
    'shadows': 'Ombres sous les textes',
    'colors': 'Couleurs bleu et blanc',
    'app': 'OptiPC façon XP',
}


def set_style(parts, on):
    """Active ou annule des parties du style XP. Une seule demande d'accord pour tout."""
    parts = [p for p in style.PARTS if p in (parts or [])]
    if not parts:
        raise RuntimeError('Aucune partie choisie.')
    started_at = iso_now()
    steps = []
    for part in parts:
        step = {'id': 'style-' + part, 'kind': 'style', 'label': STYLE_LABELS[part], 'status': 'done', 'freedBytes': 0, 'on': on}
        steps.append(step)
        if part == 'arrows':
            continue
        emit_progress({'id': step['id'], 'label': step['label'], 'status': 'start', 'message': ''})
        try:
            style.set_part(part, on)
        except Exception as exc:  # une partie ratée n'empêche pas les autres
            step.update(status='error', message=str(exc))
        if part != 'retrobar' or step['status'] == 'error':
            emit_progress(dict(step))
    if 'app' in parts:
        _window_icon()
    request = style.admin_request(parts, on)
    if request:
        helper = os.path.join(resources_dir(), 'admin-helper.ps1')
        outcome = run_admin_tasks([], [], runtime_dir(), helper, emit_progress, None, request)
        done = {x.get('task'): x.get('ok') for x in outcome.get('results', [])}
        replaced = next((x.get('replaced') for x in outcome.get('results', []) if x.get('task') == 'style-autostart'), None) or []
        if done.get('style-autostart'):
            style.autostart_done(on)
        if done.get('style-arrows'):
            style.restart_desktop()
        for step in steps:
            if step['status'] == 'error':
                continue
            if step['id'] == 'style-arrows':
                if done.get('style-arrows'):
                    step.update(message='Le bureau a été relancé pour changer les icônes.')
                else:
                    refused = outcome.get('cancelled')
                    step.update(status='cancelled' if refused else 'error', message='Refusé dans la fenêtre de Windows.' if refused else 'Windows a refusé la modification.')
            elif step['id'] == 'style-retrobar' and on and done.get('style-autostart') and replaced:
                step['message'] = "Lancement direct au démarrage, à la place de votre tâche planifiée « {} », désactivée.".format(' », « '.join(replaced if isinstance(replaced, list) else [replaced]))
            elif step['id'] == 'style-retrobar' and not done.get('style-autostart'):
                step['message'] = 'Active maintenant, mais ne se lancera pas toute seule au démarrage.' if on else 'Coupée maintenant, mais pourrait revenir au prochain démarrage.'
    for step in steps:
        emit_progress(dict(step))
    run = {
        'id': '{}-{}'.format(int(time.time() * 1000), secrets.token_hex(3)),
        'title': 'Style Windows XP ' + ('activé' if on else 'désactivé'),
        'kind': 'custom',
        'startedAt': started_at,
        'finishedAt': iso_now(),
        'freedBytes': 0,
        'steps': steps,
    }
    add_history_entry(USER_DATA_DIR, run)
    scan = _last_scan()
    return {'run': run, 'scan': attach_history(scan) if scan else None, 'style': style.info()}


UPDATE_BUSY = "Windows installe une mise à jour. Attendez qu'elle soit finie, puis réessayez."


def update_in_progress():
    res = run_powershell_file(os.path.join(resources_dir(), 'busy.ps1'), [], 20000)
    parsed = parse_json_loose(res['stdout'])
    return isinstance(parsed, dict) and parsed.get('busy') is True


def open_url(raw_url):
    allowed = {catalog.windows_update_url(), catalog.security_url(), catalog.recovery_url(), catalog.apps_url(), catalog.optional_updates_url(), catalog.power_url(), catalog.taskbar_url(), style.RETROBAR_URL} | {g['url'] for g in catalog.gpu_software().values()}
    target = raw_url if isinstance(raw_url, str) else ''
    if target not in allowed:
        return {'ok': False, 'message': 'Lien non autorisé.'}
    try:
        if target.startswith(('ms-settings:', 'windowsdefender:')):
            os.startfile(target)  # noqa: S606
        else:
            webbrowser.open(target)
        return {'ok': True}
    except Exception:
        return {'ok': False, 'message': 'Impossible d’ouvrir le lien.'}


# --- API appelée par l'interface ----------------------------------------------

def _read_script(name, timeout_ms, problem):
    parsed = parse_json_loose(run_powershell_file(os.path.join(resources_dir(), name), [], timeout_ms)['stdout'])
    if not isinstance(parsed, dict) or not parsed.get('ok'):
        raise RuntimeError(problem)
    return parsed


class Api:
    def scan(self):
        return do_scan()

    def getCachedScan(self):
        cached = _last_scan()
        return attach_history(cached) if cached else None

    def runPlan(self, raw_plan=None):
        global _busy
        with _busy_lock:
            if _busy:
                raise RuntimeError('Une optimisation est déjà en cours.')
            _busy = True
        try:
            plan = sanitize_plan(raw_plan)
            if not catalog.build_plan_steps(plan):
                raise RuntimeError('Aucune action sélectionnée.')
            # Nettoyer ou toucher au disque pendant une mise à jour peut l'abîmer.
            if (plan['categories'] or plan['adminTasks']) and update_in_progress():
                raise RuntimeError(UPDATE_BUSY)
            return execute_plan(plan, emit_progress)
        finally:
            with _busy_lock:
                _busy = False

    def setStartupApp(self, scope=None, name=None, enabled=None):
        global _busy
        with _busy_lock:
            if _busy:
                return {'ok': False, 'message': 'Une optimisation est déjà en cours.'}
            _busy = True
        try:
            return set_startup_app(scope, name, enabled is True)
        finally:
            with _busy_lock:
                _busy = False

    def getStyle(self):
        return style.info()

    def setStyle(self, parts=None, on=None):
        global _busy
        with _busy_lock:
            if _busy:
                raise RuntimeError('Une optimisation est déjà en cours.')
            _busy = True
        try:
            return set_style(parts, on is True)
        finally:
            with _busy_lock:
                _busy = False

    def chooseWallpaper(self):
        picked = WINDOW.create_file_dialog(10, allow_multiple=False, file_types=('Images (*.jpg;*.jpeg;*.png;*.bmp)',))
        path = picked[0] if isinstance(picked, (list, tuple)) and picked else picked
        if not path:
            return {'cancelled': True}
        style.set_image(path)
        return {'ok': True, 'style': style.info()}

    def getStoreApps(self):
        res = run_powershell_file(os.path.join(resources_dir(), 'storeapps.ps1'), [], 30000)
        parsed = parse_json_loose(res['stdout'])
        names = parsed.get('names') if isinstance(parsed, dict) else None
        return names if isinstance(names, list) else [names] if names else []

    def setRefreshRate(self, hz=None):
        global _cached_scan
        result = display.set_rate(hz)
        _changed()
        if _cached_scan and result.get('display'):
            _cached_scan['display'] = result['display']
            save_scan_cache(USER_DATA_DIR, _cached_scan)
        return result

    def getHardware(self):
        hardware = _read_script('hardware.ps1', 90000, "La lecture du matériel n'a pas abouti.")
        hardware['readAt'] = iso_now()
        save_hardware_cache(USER_DATA_DIR, hardware)
        return hardware

    def getCachedHardware(self):
        return load_hardware_cache(USER_DATA_DIR)

    def testNetwork(self):
        return _read_script('network.ps1', 60000, "Le test de connexion n'a pas abouti.")

    def getLive(self):
        return machine.live()

    def saveReport(self, sections=None):
        picked = WINDOW.create_file_dialog(30, save_filename='Rapport OptiPC.html', file_types=('Page web (*.html)',))
        path = picked[0] if isinstance(picked, (list, tuple)) and picked else picked
        if not path:
            return {'cancelled': True}
        if not path.lower().endswith('.html'):
            path += '.html'
        with open(path, 'w', encoding='utf-8') as f:
            f.write(machine.report_html(sections))
        return {'ok': True, 'name': os.path.basename(path)}

    def checkCompression(self):
        """Vérification poussée, à la demande : bien plus de fichiers regardés que pendant l'analyse."""
        global _cached_scan
        scan = _last_scan()
        if not scan:
            return do_scan()
        found = disk.compression(scan['disk']['drive'], True)
        _changed()
        scan['disk'].update(found)
        _cached_scan = attach_history(scan)
        save_scan_cache(USER_DATA_DIR, _cached_scan)
        return _cached_scan

    def getMemoryUse(self):
        return processes.usage()

    def findBigFiles(self):
        return bigfiles.find_big_files()

    def revealFile(self, path=None):
        return bigfiles.reveal(path)

    def getCatalog(self):
        return catalog.public_catalog()

    def getCachedUpdates(self):
        return load_updates_cache(USER_DATA_DIR)

    def checkUpdates(self):
        return check_updates()

    def openUrl(self, raw_url=None):
        return open_url(raw_url)

    def getAppInfo(self):
        return {'version': APP_VERSION, 'xp': style.app_on()}

    def setWindowTheme(self, raw_theme=None):
        return None

    def restartPc(self):
        with _busy_lock:
            if _busy:
                return {'ok': False, 'message': 'Une optimisation est en cours.'}
        if update_in_progress():
            return {'ok': False, 'message': UPDATE_BUSY}
        res = run_exe('shutdown.exe', ['/r', '/t', '5'], 15000)
        if res['code'] == 0:
            return {'ok': True}
        return {'ok': False, 'message': 'Windows a refusé le redémarrage.'}

    def clearHistory(self):
        global _cached_scan
        clear_history(USER_DATA_DIR)
        if _cached_scan:
            _cached_scan = attach_history(_cached_scan)
            save_scan_cache(USER_DATA_DIR, _cached_scan)
            return _cached_scan
        return do_scan()

    # --- Contrôles de fenêtre (barre de titre personnalisée) -------------------

    def winMinimize(self):
        _window_state('minimize')
        return True

    def winToggleMax(self):
        return _window_state('toggle')

    def winClose(self):
        _window_state('close')
        return True

    def winDragStart(self):
        return _window_state('drag')

    def winResizeStart(self, edge=None):
        from . import win

        return win.resize_start(edge)


def _window_icon():
    from . import win

    win.apply_icon()


def _window_state(action):
    from . import win

    return win.window_action(action)
