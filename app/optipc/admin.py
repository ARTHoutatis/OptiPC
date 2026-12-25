"""Exécution des tâches administrateur via admin-helper.ps1 (une seule fenêtre UAC)."""
import json
import os
import secrets
import time

from . import catalog
from .ps import launch_elevated_helper, process_ended

BOOT_GRACE_S = 120.0
HARD_TIMEOUT_S = 180 * 60.0
IDLE_TIMEOUT_S = 15 * 60.0


def _label_for(task):
    if not task:
        return None
    definition = catalog.admin_tasks().get(task)
    if definition:
        return {'name': definition['name'], 'progressMessage': definition['progressMessage']}
    tweak = catalog.tweak_by_id(task)
    if tweak:
        return {'name': tweak['name'], 'progressMessage': 'Application du réglage'}
    return None


def run_admin_tasks(tasks, tweaks, runtime_dir, helper_path, emit, startup_apps=None, style=None):
    startup_apps = startup_apps or []
    if not tasks and not tweaks and not startup_apps and not style:
        return {'cancelled': False, 'results': []}
    os.makedirs(runtime_dir, exist_ok=True)
    token = secrets.token_hex(6)
    plan_path = os.path.join(runtime_dir, 'plan-{}.json'.format(token))
    log_path = os.path.join(runtime_dir, 'log-{}.jsonl'.format(token))
    result_path = os.path.join(runtime_dir, 'result-{}.json'.format(token))

    plan = {'token': token, 'tasks': tasks, 'tweaks': tweaks, 'startupApps': startup_apps, 'style': style, 'logPath': log_path, 'resultPath': result_path}
    with open(plan_path, 'w', encoding='utf-8') as f:
        json.dump(plan, f)

    state = {'offset': 0, 'booted': False, 'last_activity': time.monotonic()}

    def drain_log():
        try:
            with open(log_path, 'rb') as f:
                data = f.read()
        except OSError:
            return
        if len(data) <= state['offset']:
            return
        last_nl = data.rfind(b'\n', state['offset'])
        if last_nl < state['offset']:
            return
        complete = data[state['offset'] : last_nl].decode('utf-8', errors='replace')
        state['offset'] = last_nl + 1
        for line in complete.split('\n'):
            line = line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line)
            except ValueError:
                continue
            status = parsed.get('status')
            if status == 'boot':
                state['booted'] = True
                state['last_activity'] = time.monotonic()
                continue
            task = parsed.get('task')
            definition = _label_for(task)
            if not task or not definition:
                continue
            state['last_activity'] = time.monotonic()
            if status == 'start':
                emit({'id': task, 'label': definition['name'], 'status': 'start', 'message': definition['progressMessage'] + '…'})
            elif status == 'progress':
                elapsed = parsed.get('elapsed') if isinstance(parsed.get('elapsed'), (int, float)) else 0
                spent = '{:.0f} min'.format(elapsed // 60) if elapsed >= 120 else '{:.0f} s'.format(elapsed)
                msg = '{}… ({})'.format(definition['progressMessage'], spent) if elapsed >= 2 else definition['progressMessage'] + '…'
                ev = {'id': task, 'label': definition['name'], 'status': 'progress', 'message': msg}
                if isinstance(parsed.get('percent'), (int, float)) and parsed.get('percent') >= 0:
                    ev['percent'] = parsed.get('percent')
                emit(ev)
            elif status == 'done':
                # Chaque étape est marquée finie dès qu'elle l'est, sans attendre les suivantes.
                emit({'id': task, 'label': definition['name'], 'status': 'done', 'freedBytes': max(0, parsed.get('freedBytes') or 0)})
            elif status == 'error':
                emit({'id': task, 'label': definition['name'], 'status': 'error', 'message': 'La tâche a échoué.'})

    def cleanup_files():
        for path in (plan_path, log_path, result_path):
            try:
                os.remove(path)
            except OSError:
                pass

    emit({'status': 'info', 'message': 'Windows va demander votre accord…'})

    launch = launch_elevated_helper(helper_path, plan_path)
    if not launch.get('ok') or launch.get('cancelled') or not launch.get('started'):
        cleanup_files()
        if launch.get('cancelled'):
            return {'cancelled': True, 'results': []}
        return {'cancelled': False, 'error': "Windows n'a pas pu ouvrir la demande d'accord. Réessayez.", 'results': []}

    started_at = time.monotonic()
    ended_at = None
    payload = None
    error = None
    while payload is None:
        drain_log()
        try:
            with open(result_path, 'r', encoding='utf-8-sig') as f:
                raw = f.read()
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed.get('token') == token and parsed.get('results') is not None:
                payload = parsed
                break
            error = "Le script d'administration n'a pas renvoyé de résultat valide."
            break
        except (OSError, ValueError):
            pass
        now = time.monotonic()
        if ended_at is None and process_ended(launch.get('process')):
            ended_at = now
        if ended_at is not None and now - ended_at > 3:
            error = "Le script d'administration s'est arrêté avant la fin. Réessayez."
            break
        if not state['booted']:
            if now - started_at > BOOT_GRACE_S:
                error = "Le script d'administration n'a pas pu démarrer. Autorisez la fenêtre d'administration puis réessayez."
                break
        elif now - started_at > HARD_TIMEOUT_S:
            error = "Le script d'administration a pris trop de temps et a été abandonné."
            break
        elif now - state['last_activity'] > IDLE_TIMEOUT_S:
            error = "Le script d'administration ne répond plus. Réessayez l'opération."
            break
        time.sleep(0.1)

    drain_log()
    cleanup_files()
    if not payload or payload.get('results') is None:
        return {'cancelled': False, 'error': error or "Le script d'administration n'a pas renvoyé de résultat valide.", 'results': []}
    raw_results = payload['results']
    results = raw_results if isinstance(raw_results, list) else [raw_results]
    return {'cancelled': False, 'results': results}
