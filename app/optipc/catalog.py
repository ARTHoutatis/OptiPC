"""Données du catalogue partagé (exportées par scripts/build-lite.mjs) et calculs associés."""
import json

_CATALOG = {}


def init(path):
    global _CATALOG
    with open(path, 'r', encoding='utf-8') as f:
        _CATALOG = json.load(f)
    _CATALOG['categoriesById'] = {c['id']: c for c in _CATALOG['categories']}
    _CATALOG['tweaksById'] = {t['id']: t for t in _CATALOG['tweaks']}


def public_catalog():
    """Catalogue envoyé à l'interface."""
    return {k: v for k, v in _CATALOG.items() if k not in ('categoriesById', 'tweaksById')}


def categories():
    return _CATALOG['categories']


def category_by_id(cat_id):
    return _CATALOG['categoriesById'].get(cat_id)


def admin_tasks():
    return _CATALOG['adminTasks']


def tweaks():
    return _CATALOG['tweaks']


def tweak_by_id(tweak_id):
    return _CATALOG['tweaksById'].get(tweak_id)


def category_to_admin_task():
    return _CATALOG['categoryToAdminTask']


def gpu_software():
    return _CATALOG['gpuSoftware']


def windows_update_url():
    return _CATALOG['windowsUpdateUrl']


def security_url():
    return _CATALOG['securityUrl']


def recovery_url():
    return _CATALOG['recoveryUrl']


def apps_url():
    return _CATALOG['appsUrl']


def optional_updates_url():
    return _CATALOG['optionalUpdatesUrl']


def taskbar_url():
    return _CATALOG['taskbarUrl']


def power_url():
    return _CATALOG['powerUrl']


def build_plan_steps(plan):
    steps = []
    seen = set()
    for cid in plan.get('categories', []):
        if category_to_admin_task().get(cid):
            continue
        if cid in seen:
            continue
        definition = category_by_id(cid)
        if not definition:
            continue
        seen.add(cid)
        steps.append({'id': cid, 'label': definition['name'], 'admin': False})
    if plan.get('storageSense') is not None and 'storage-sense' not in seen:
        seen.add('storage-sense')
        steps.append({'id': 'storage-sense', 'label': 'Nettoyage automatique de Windows', 'admin': False})
    for ta in plan.get('tweaks', []):
        definition = tweak_by_id(ta.get('id'))
        if not definition or definition.get('admin'):
            continue
        if definition['id'] in seen:
            continue
        seen.add(definition['id'])
        steps.append({'id': definition['id'], 'label': definition['name'], 'admin': False})
    tasks = []
    for cid in plan.get('categories', []):
        t = category_to_admin_task().get(cid)
        if t and t not in tasks:
            tasks.append(t)
    for t in plan.get('adminTasks', []):
        if t not in tasks:
            tasks.append(t)
    for t in tasks:
        if t in seen:
            continue
        definition = admin_tasks().get(t)
        if not definition:
            continue
        seen.add(t)
        steps.append({'id': t, 'label': definition['name'], 'admin': True})
    for ta in plan.get('tweaks', []):
        definition = tweak_by_id(ta.get('id'))
        if not definition or not definition.get('admin'):
            continue
        if definition['id'] in seen:
            continue
        seen.add(definition['id'])
        steps.append({'id': definition['id'], 'label': definition['name'], 'admin': True})
    return steps


def plan_title(plan):
    planned = build_plan_steps(plan)
    if len(planned) == 1:
        return planned[0]['label']
    return 'Optimisation personnalisée'


def is_optimization(entry):
    """Vrai si au moins une optimisation a réussi : ni échec, ni annulation, ni style."""
    return any(x.get('status') == 'done' and x.get('kind') != 'style' and x.get('on') is not False for x in entry.get('steps', []))


def compute_stats(history):
    total_freed = 0
    last_run_at = None
    last_disk_check = None
    for entry in history:
        total_freed += entry.get('freedBytes') or 0
        started = entry.get('startedAt')
        if started and (not last_run_at or started > last_run_at) and is_optimization(entry):
            last_run_at = started
        disk = None
        for s in entry.get('steps', []):
            if s.get('id') == 'check-disk' and s.get('status') in ('done', 'error'):
                disk = s
                break
        if disk and (not last_disk_check or (started or '') > last_disk_check['at']):
            d = {'at': started, 'ok': disk.get('status') == 'done'}
            if disk.get('message') is not None:
                d['message'] = disk.get('message')
            last_disk_check = d
    return {
        'totalFreedBytes': total_freed,
        'runsCount': len(history),
        'lastRunAt': last_run_at,
        'lastDiskCheck': last_disk_check,
    }


# --- Score ---------------------------------------------------------------------

def _clamp01(v):
    return max(0.0, min(1.0, v))


def _category_earned(byte_count, clean_bytes, heavy_bytes, residual_bytes):
    residual = min(max(residual_bytes, 0), clean_bytes * 0.6)
    if byte_count <= residual:
        return 1.0
    if byte_count <= clean_bytes:
        return 1.0 - 0.5 * ((byte_count - residual) / (clean_bytes - residual))
    return 1.0 - (0.5 + 0.5 * _clamp01((byte_count - clean_bytes) / (heavy_bytes - clean_bytes)))


PERFORMANCE_WEIGHTS = [('startup', 7)]
INTERFACE_WEIGHTS = [
    ('ai', 3),
    ('ads', 3),
    ('menudelay', 2),
]


def _tweak_earned(state):
    if state == 'on':
        return 1.0
    if state == 'partial':
        return 0.5
    return 0.0


def _tweak_part(scan, weights):
    raw = 0.0
    scored = 0.0
    for tid, weight in weights:
        state = (scan.get('tweaks') or {}).get(tid) or 'off'
        if state == 'na':
            continue
        scored += weight
        raw += weight * _tweak_earned(state)
    if scored == 0:
        # Rien à régler sur ce PC : cette partie ne compte pas dans le score.
        return {'maxPoints': 0, 'ratio': 1.0, 'done': True}
    applicable_max = scored
    ratio = (raw / applicable_max) if applicable_max > 0 else 0.0
    done = applicable_max > 0 and raw >= applicable_max - 1e-9
    return {'maxPoints': applicable_max, 'ratio': ratio, 'done': done}


def compute_score(scan):
    cleanup_max = 54
    cleanup_weight = 0
    cleanup_earned = 0.0
    for definition in categories():
        cat = next((c for c in scan.get('categories', []) if c.get('id') == definition['id']), None)
        byte_count = (cat or {}).get('bytes', 0) or 0
        cleanup_weight += definition['points']
        cleanup_earned += definition['points'] * _category_earned(
            byte_count, definition['cleanBytes'], definition['heavyBytes'], definition['residualBytes']
        )
    cleanup_ratio = (cleanup_earned / cleanup_weight) if cleanup_weight > 0 else 0.0
    trim_done = (scan.get('trim') or {}).get('enabled') is True
    storage_max = 60
    storage_raw = cleanup_ratio * cleanup_max + (6 if trim_done else 0)
    storage_done = storage_raw >= storage_max - 1e-9
    parts = [
        {'id': 'storage', 'maxPoints': storage_max, 'ratio': storage_raw / storage_max, 'done': storage_done},
        {'id': 'performance', **_tweak_part(scan, PERFORMANCE_WEIGHTS)},
        {'id': 'interface', **_tweak_part(scan, INTERFACE_WEIGHTS)},
    ]
    applicable_max = sum(p['maxPoints'] for p in parts)
    earned = sum(p['ratio'] * p['maxPoints'] for p in parts)
    all_done = applicable_max > 0 and all(p['done'] for p in parts)
    if applicable_max > 0:
        total = 100 if all_done else min(99, round((100 * earned) / applicable_max))
    else:
        total = 0
    total = int(total)
    level = 'excellent' if total >= 90 else 'good' if total >= 75 else 'fair' if total >= 50 else 'low'
    return {'total': total, 'level': level, 'parts': parts}


def compute_score_total(scan):
    return compute_score(scan)['total']
