"""État persistant (historique et dernière analyse), compatible avec la version Electron."""
import json
import os

from . import catalog

STATE_VERSION = 1
UPDATES_CACHE_VERSION = 2
MAX_HISTORY = 80
SCAN_CACHE_VERSION = 1
HARDWARE_CACHE_VERSION = 2


def _read_json(user_data_dir, name):
    try:
        with open(os.path.join(user_data_dir, name), 'r', encoding='utf-8-sig') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return None


def _write_json(user_data_dir, name, data):
    try:
        os.makedirs(user_data_dir, exist_ok=True)
        path = os.path.join(user_data_dir, name)
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(path + '.tmp', path)
    except OSError:
        pass


def load_state(user_data_dir):
    parsed = _read_json(user_data_dir, 'state.json')
    if parsed is None:
        return {'version': STATE_VERSION, 'history': [], 'lastDone': {}, 'upgraded': False, 'reboot': {'at': '', 'ids': {}}}
    history = parsed.get('history')
    if not isinstance(history, list):
        history = []
    history = [h for h in history if isinstance(h, dict) and isinstance(h.get('id'), str)][:MAX_HISTORY]
    last_done = parsed.get('lastDone')
    if not isinstance(last_done, dict):
        last_done = {}
    last_done = {k: v for k, v in last_done.items() if isinstance(v, dict) and isinstance(v.get('at'), str)}
    # Reprend les dates des optimisations faites avant la version 1.1.
    for entry in history:
        _merge_last_done(last_done, entry)
    reboot = parsed.get('reboot')
    if not isinstance(reboot, dict) or not isinstance(reboot.get('ids'), dict) or not isinstance(reboot.get('at'), str):
        reboot = {'at': '', 'ids': {}}
    return {
        'version': STATE_VERSION,
        'history': history,
        'lastDone': last_done,
        # Vrai si OptiPC était utilisé avant la 1.2, qui a retiré certains réglages.
        'upgraded': parsed.get('upgraded', True) is True,
        # Réglages qui attendent un redémarrage, gardés même si OptiPC est fermé.
        'reboot': reboot,
    }


def _merge_reboot(waiting, entry):
    for step in entry.get('steps') or []:
        if step.get('status') != 'done':
            continue
        known = waiting['ids'].get(step['id'])
        if known is not None and isinstance(step.get('on'), bool) and step['on'] != known:
            del waiting['ids'][step['id']]  # revenu comme avant : plus rien à appliquer
        elif step.get('reboot'):
            waiting['ids'][step['id']] = step.get('on')
            waiting['at'] = entry.get('finishedAt') or ''


def _merge_last_done(last_done, entry):
    """Garde, pour chaque action réussie, la date la plus récente."""
    at = entry.get('finishedAt') or entry.get('startedAt')
    if not isinstance(at, str):
        return
    for step in entry.get('steps') or []:
        if not isinstance(step, dict) or step.get('status') != 'done' or not isinstance(step.get('id'), str):
            continue
        known = last_done.get(step['id'])
        if known and known['at'] >= at:
            continue
        item = {'at': at}
        if step.get('kind') == 'clean' or step['id'].startswith('clean-'):
            item['freedBytes'] = step.get('freedBytes') or 0
        if isinstance(step.get('on'), bool):
            item['on'] = step['on']
        last_done[step['id']] = item


def save_state(user_data_dir, state):
    _write_json(user_data_dir, 'state.json', state)


def add_history_entry(user_data_dir, entry):
    state = load_state(user_data_dir)
    state['history'] = [entry] + [h for h in state['history'] if h.get('id') != entry.get('id')]
    state['history'] = state['history'][:MAX_HISTORY]
    _merge_last_done(state['lastDone'], entry)
    _merge_reboot(state['reboot'], entry)
    save_state(user_data_dir, state)
    return state['history']


def clear_history(user_data_dir):
    # Les dates de dernière optimisation (lastDone) sont conservées.
    state = load_state(user_data_dir)
    state['history'] = []
    save_state(user_data_dir, state)


def _is_usable_scan(raw):
    if not isinstance(raw, dict):
        return False
    for key in (
        'os',
        'device',
        'disk',
        'compact',
        'storageSense',
        'trim',
        'gpu',
        'bios',
        'vcredist',
        'tweaks',
        'startup',
    ):
        if not isinstance(raw.get(key), dict):
            return False
    if not isinstance(raw.get('scannedAt'), str) or not isinstance(raw.get('categories'), list):
        return False
    cats = raw['categories']
    for definition in catalog.categories():
        cat = next((c for c in cats if isinstance(c, dict) and c.get('id') == definition['id']), None)
        if (
            not cat
            or not isinstance(cat.get('bytes'), (int, float))
            or not isinstance(cat.get('files'), (int, float))
            or not isinstance(cat.get('accessible'), bool)
        ):
            return False
    return True


def load_scan_cache(user_data_dir):
    parsed = _read_json(user_data_dir, 'scan-cache.json') or {}
    scan = parsed.get('scan')
    return scan if parsed.get('version') == SCAN_CACHE_VERSION and _is_usable_scan(scan) else None


def save_scan_cache(user_data_dir, scan):
    _write_json(user_data_dir, 'scan-cache.json', {'version': SCAN_CACHE_VERSION, 'scan': scan})


def load_updates_cache(user_data_dir):
    parsed = _read_json(user_data_dir, 'updates-cache.json') or {}
    updates = parsed.get('updates')
    return updates if parsed.get('version') == UPDATES_CACHE_VERSION and isinstance(updates, dict) and updates.get('ok') else None


def save_updates_cache(user_data_dir, updates):
    _write_json(user_data_dir, 'updates-cache.json', {'version': UPDATES_CACHE_VERSION, 'updates': updates})


def load_hardware_cache(user_data_dir):
    parsed = _read_json(user_data_dir, 'hardware-cache.json') or {}
    hardware = parsed.get('hardware')
    return hardware if parsed.get('version') == HARDWARE_CACHE_VERSION and isinstance(hardware, dict) and hardware.get('ok') else None


def save_hardware_cache(user_data_dir, hardware):
    _write_json(user_data_dir, 'hardware-cache.json', {'version': HARDWARE_CACHE_VERSION, 'hardware': hardware})
