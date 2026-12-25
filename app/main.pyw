import os
import sys
import traceback

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)


def data_dir():
    # Version portable : les données restent à côté de l'appli (clé USB, par exemple).
    root = os.path.dirname(APP_DIR)
    if os.path.exists(os.path.join(root, 'portable.txt')):
        return os.path.join(root, 'donnees')
    return os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'), 'OptiPC')


def main():
    from optipc import backend, catalog, win

    user_data = data_dir()
    os.makedirs(user_data, exist_ok=True)
    catalog.init(os.path.join(APP_DIR, 'catalog.json'))
    backend.configure(APP_DIR, user_data)
    api = backend.Api()
    renderer_dir = os.path.join(APP_DIR, 'renderer')
    win.start(APP_DIR, user_data, renderer_dir, api)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        try:
            log_path = os.path.join(data_dir(), 'lite-error.log')
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            with open(log_path, 'a', encoding='utf-8') as f:
                traceback.print_exc(file=f)
        except Exception:
            pass
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, "OptiPC n'a pas pu démarrer.\n\nVérifiez que Microsoft Edge WebView2 est installé, puis réessayez.", 'OptiPC', 0x10)
        except Exception:
            pass
        sys.exit(1)
