"""Dernière version de Visual C++ publiée par Microsoft, lue sans télécharger tout le fichier."""
import struct
import urllib.request

try:
    import winreg
except ImportError:  # tests hors Windows
    winreg = None

URL = 'https://aka.ms/vc14/vc_redist.x64.exe'
HEAD_BYTES = 2 * 1024 * 1024
SIGNATURE = struct.pack('<I', 0xFEEF04BD)


def version_from_exe(data):
    """Numéro de version inscrit dans l'en-tête d'un programme Windows (VS_FIXEDFILEINFO)."""
    at = data.find(SIGNATURE)
    if data[:2] != b'MZ' or at < 0 or len(data) < at + 16:
        return None
    high, low = struct.unpack_from('<II', data, at + 8)
    return '{}.{}.{}.{}'.format(high >> 16, high & 0xFFFF, low >> 16, low & 0xFFFF)


def installed():
    """Versions installées, lues dans le registre."""
    found = {'x64': None, 'x86': None}
    for arch in found:
        for base in (r'SOFTWARE\Microsoft', r'SOFTWARE\WOW6432Node\Microsoft'):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'{}\VisualStudio\14.0\VC\Runtimes\{}'.format(base, arch)) as key:
                    if winreg.QueryValueEx(key, 'Installed')[0] == 1:
                        found[arch] = found[arch] or str(winreg.QueryValueEx(key, 'Version')[0])
            except (OSError, AttributeError):
                continue
    return found


def latest_version(url=URL):
    try:
        request = urllib.request.Request(url, headers={'Range': 'bytes=0-{}'.format(HEAD_BYTES - 1), 'User-Agent': 'OptiPC'})
        with urllib.request.urlopen(request, timeout=20) as response:
            version = version_from_exe(response.read(HEAD_BYTES))
    except (OSError, ValueError):
        return None
    return version if version and version.startswith('14.') else None
