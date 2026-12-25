"""Fabrique OptiPC-Installation.exe à partir du code.

    pip install -r construction/outils.txt
    python construction/construire.py

Il faut aussi NSIS (https://nsis.sourceforge.io).
Python (python.org) et les bibliothèques sont téléchargés, puis comparés aux empreintes écrites ici.
Le numéro de version se change à un seul endroit : APP_VERSION dans app/optipc/backend.py.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent
STAGE = RACINE / 'stage'
CACHE = RACINE / 'telechargements'

# Dernière version 3.12 fournie toute prête par python.org, signée par la Python Software Foundation.
PYTHON_URL = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip'
PYTHON_SHA256 = '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3'
# Où Python cherche ses modules : seulement dans le dossier d'OptiPC.
PYTHON_PTH = 'python312.zip\n.\nLib\\site-packages\nimport site\n'

CC = [sys.executable, '-m', 'ziglang', 'cc', '-target', 'x86_64-windows-gnu', '-Os', '-s', '-municode', '-Wl,--subsystem,windows']


def trouver_makensis():
    places = [os.environ.get('MAKENSIS'), shutil.which('makensis')]
    places += [str(Path(os.environ.get(v, '')) / 'NSIS' / 'makensis.exe') for v in ('ProgramFiles(x86)', 'ProgramFiles')]
    return next((p for p in places if p and Path(p).is_file()), None)


def mettre_version(version):
    virgules = ','.join((version.split('.') + ['0', '0', '0'])[:4])
    nsi = ICI / 'setup.nsi'
    texte = nsi.read_text(encoding='utf-8')
    texte = re.sub(r'(!define VERSION ).+', r'\g<1>' + version, texte)
    texte = re.sub(r'(VIProductVersion ).+', r'\g<1>' + virgules.replace(',', '.'), texte)
    nsi.write_text(texte, encoding='utf-8', newline='\n')
    for nom in ('launcher.rc', 'barre.rc'):
        rc = ICI / nom
        texte = rc.read_text(encoding='utf-8')
        texte = re.sub(r'(?m)^((?:FILE|PRODUCT)VERSION ).+', r'\g<1>' + virgules, texte)
        texte = re.sub(r'("(?:File|Product)Version", )"[^"]+"', r'\g<1>"' + version + '"', texte)
        rc.write_text(texte, encoding='utf-8', newline='\n')


def preparer_python(dossier):
    CACHE.mkdir(exist_ok=True)
    archive = CACHE / PYTHON_URL.rsplit('/', 1)[1]
    if not archive.is_file():
        print('Téléchargement de', PYTHON_URL)
        urllib.request.urlretrieve(PYTHON_URL, archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != PYTHON_SHA256:
        archive.unlink()
        sys.exit("L'archive de Python ne correspond pas à l'empreinte attendue.")
    with zipfile.ZipFile(archive) as z:
        z.extractall(dossier)
    (dossier / 'python.cat').unlink(missing_ok=True)
    (dossier / 'python312._pth').write_text(PYTHON_PTH, encoding='ascii', newline='\n')


def installer_bibliotheques(dossier):
    cible = dossier / 'Lib' / 'site-packages'
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '--no-compile', '--no-deps', '--require-hashes',
                    '--platform', 'win_amd64', '--python-version', '3.12', '--implementation', 'cp',
                    '--target', str(cible), '-r', str(ICI / 'bibliotheques.txt')], check=True)
    # Raccourcis de commande de pip : inutiles, et ce sont des .exe de plus.
    for nom in ('bin', 'Scripts'):
        shutil.rmtree(cible / nom, ignore_errors=True)
    (cible / 'webview' / 'lib' / 'pywebview-android.jar').unlink(missing_ok=True)


def main():
    makensis = trouver_makensis()
    if not makensis:
        sys.exit('NSIS introuvable. Installez-le depuis https://nsis.sourceforge.io')
    version = re.search(r"APP_VERSION = '([^']+)'", (RACINE / 'app/optipc/backend.py').read_text(encoding='utf-8')).group(1)
    mettre_version(version)

    shutil.rmtree(STAGE, ignore_errors=True)
    STAGE.mkdir()
    preparer_python(STAGE / 'python')
    installer_bibliotheques(STAGE / 'python')
    shutil.copytree(RACINE / 'app', STAGE / 'app', ignore=shutil.ignore_patterns('__pycache__'))
    # Le lanceur de l'appli, et celui qui prépare la barre XP avant l'ouverture du bureau.
    subprocess.run(CC + ['launcher.c', 'launcher.rc', '-o', str(STAGE / 'OptiPC.exe'), '-luser32'], cwd=ICI, check=True)
    subprocess.run(CC + ['barre.c', 'barre.rc', '-o', str(STAGE / 'app/resources/style/barre-xp.exe'), '-luser32', '-lshell32'], cwd=ICI, check=True)
    for pdb in STAGE.rglob('*.pdb'):
        pdb.unlink()
    subprocess.run([makensis, '-INPUTCHARSET', 'UTF8', '-V2', 'setup.nsi'], cwd=ICI, check=True)
    print('Version', version, ':', RACINE / 'OptiPC-Installation.exe')


if __name__ == '__main__':
    main()
