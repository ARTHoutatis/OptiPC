"""Essai sur une machine de test : lance de vraies actions administrateur avec OptiPC installée.

Réservé à GitHub Actions, où Windows accepte sans question. Ne pas lancer sur son PC.
"""
import os
import sys
import tempfile

if os.environ.get('GITHUB_ACTIONS') != 'true':
    sys.exit('Cet essai est réservé à GitHub Actions.')
sys.stdout.reconfigure(encoding='utf-8')
app = os.path.join(os.environ['LOCALAPPDATA'], 'Programs', 'OptiPC', 'app')
sys.path.insert(0, app)

from optipc import admin, catalog  # noqa: E402

TACHES = ['trim-enable', 'clean-windows-temp', 'install-vcredist']
catalog.init(os.path.join(app, 'catalog.json'))
# Un espace et un accent, comme dans certains noms d'utilisateur.
dossier = os.path.join(tempfile.mkdtemp(), "Essai d'été")
os.makedirs(dossier)
retour = admin.run_admin_tasks(TACHES, [], dossier, os.path.join(app, 'resources', 'admin-helper.ps1'), lambda e: print(e.get('id'), e.get('status'), e.get('message', '')))
print(retour)
reussies = [r['task'] for r in retour['results'] if r.get('ok')]
if retour.get('error') or sorted(reussies) != sorted(TACHES):
    sys.exit('Une action administrateur a échoué.')
print('Actions administrateur : tout est bon.')
