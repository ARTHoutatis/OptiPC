"""Recherche des plus gros fichiers personnels. Lecture seule : rien n'est supprimé."""
import heapq
import os
import stat as statmod
import subprocess

MIN_BYTES = 50 * 1024 * 1024
MAX_FILES = 40
SKIP_AT_HOME = {'appdata'}
CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000  # fichiers OneDrive non présents sur le disque

_last_paths = set()


def find_big_files(home=None):
    global _last_paths
    home = home or os.path.expanduser('~')
    heap = []
    stack = [home]
    while stack:
        folder = stack.pop()
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            try:
                st = entry.stat(follow_symlinks=False)
                attrs = getattr(st, 'st_file_attributes', 0)
                if entry.is_symlink():
                    continue
                if statmod.S_ISDIR(st.st_mode):
                    # OneDrive marque ses dossiers comme points de reparse : seules les vraies jonctions sont ignorées.
                    is_junction = getattr(entry, 'is_junction', None)
                    if (is_junction and is_junction()) or (folder == home and entry.name.lower() in SKIP_AT_HOME):
                        continue
                    stack.append(entry.path)
                elif st.st_size >= MIN_BYTES and not attrs & CLOUD_ONLY:
                    item = (st.st_size, entry.path, st.st_mtime)
                    if len(heap) < MAX_FILES:
                        heapq.heappush(heap, item)
                    else:
                        heapq.heappushpop(heap, item)
            except OSError:
                continue
    files = [
        {
            'path': path,
            'name': os.path.basename(path),
            'folder': os.path.relpath(os.path.dirname(path), home),
            'bytes': size,
            'modifiedMs': int(mtime * 1000),
        }
        for size, path, mtime in sorted(heap, reverse=True)
    ]
    _last_paths = {f['path'] for f in files}
    return files


def reveal(path):
    """Ouvre l'Explorateur sur un fichier trouvé par la dernière recherche."""
    if path not in _last_paths:
        return {'ok': False, 'message': 'Relancez la recherche.'}
    if not os.path.exists(path):
        return {'ok': False, 'message': "Ce fichier n'existe plus."}
    subprocess.Popen('explorer.exe /select,"{}"'.format(path))
    return {'ok': True}
