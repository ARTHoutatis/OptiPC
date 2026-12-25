#include <windows.h>
// Lance l'appli avec le Python livré à côté.
int WINAPI wWinMain(HINSTANCE h, HINSTANCE p, PWSTR a, int s) {
  static wchar_t dir[32768], cmd[70000];
  DWORD n = GetModuleFileNameW(NULL, dir, 32768);
  while (n > 0 && dir[n - 1] != L'\\') n--;
  dir[n ? n - 1 : 0] = 0;
  lstrcpyW(cmd, L"\""); lstrcatW(cmd, dir); lstrcatW(cmd, L"\\python\\pythonw.exe\" -I \"");
  lstrcatW(cmd, dir); lstrcatW(cmd, L"\\app\\main.pyw\"");
  STARTUPINFOW si = { sizeof si }; PROCESS_INFORMATION pi;
  if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
    MessageBoxW(NULL, L"Des fichiers d'OptiPC sont manquants. T\u00e9l\u00e9chargez-le de nouveau.", L"OptiPC", MB_ICONERROR);
    return 1;
  }
  AllowSetForegroundWindow(pi.dwProcessId);
  CloseHandle(pi.hThread); CloseHandle(pi.hProcess);
  return 0;
}
