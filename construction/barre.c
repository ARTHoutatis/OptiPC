// Lance RetroBar et garde la barre de Windows invisible pendant son chargement.
// Si RetroBar ne demarre pas ou plante, la barre de Windows est remise.
#include <windows.h>
#include <tlhelp32.h>
#include <shellapi.h>

static DWORD retrobar_pid(void) {
    DWORD pid = 0;
    HANDLE s = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (s == INVALID_HANDLE_VALUE) return 0;
    DWORD mine = 0;
    ProcessIdToSessionId(GetCurrentProcessId(), &mine);
    PROCESSENTRY32W e; e.dwSize = sizeof e;
    for (BOOL ok = Process32FirstW(s, &e); ok; ok = Process32NextW(s, &e)) {
        DWORD session = 0;
        if (lstrcmpiW(e.szExeFile, L"RetroBar.exe") == 0 && ProcessIdToSessionId(e.th32ProcessID, &session) && session == mine) { pid = e.th32ProcessID; break; }
    }
    CloseHandle(s);
    return pid;
}

// RetroBar cree aussi une fenetre "Shell_TrayWnd" : seules celles de Windows comptent.
static void windows_bars(DWORD skip, BOOL show) {
    static const wchar_t *names[] = { L"Shell_TrayWnd", L"Shell_SecondaryTrayWnd" };
    for (int i = 0; i < 2; i++) {
        HWND w = NULL;
        while ((w = FindWindowExW(NULL, w, names[i], NULL)) != NULL) {
            DWORD pid = 0;
            GetWindowThreadProcessId(w, &pid);
            if (skip && pid == skip) continue;
            if (show) ShowWindowAsync(w, SW_SHOWNA);
            else if (IsWindowVisible(w)) ShowWindowAsync(w, SW_HIDE);
        }
    }
}

struct look { DWORD pid; BOOL found; };
static BOOL CALLBACK look_bar(HWND w, LPARAM p) {
    struct look *l = (struct look *)p;
    DWORD pid = 0; RECT r;
    GetWindowThreadProcessId(w, &pid);
    if (pid == l->pid && IsWindowVisible(w) && GetWindowRect(w, &r) && r.right - r.left >= 400 && r.bottom - r.top >= 15 && r.bottom - r.top <= 400) { l->found = TRUE; return FALSE; }
    return TRUE;
}

int WINAPI wWinMain(HINSTANCE a, HINSTANCE b, PWSTR c, int d) {
    int argc = 0;
    LPWSTR *argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!argv || argc < 2) return 2;
    SetPriorityClass(GetCurrentProcess(), HIGH_PRIORITY_CLASS);

    DWORD pid = retrobar_pid();
    if (!pid) {
        wchar_t dir[MAX_PATH * 2];
        if (lstrlenW(argv[1]) >= MAX_PATH * 2) return 2;
        lstrcpyW(dir, argv[1]);
        for (int i = lstrlenW(dir); i > 0; i--) if (dir[i] == L'\\') { dir[i] = 0; break; }
        STARTUPINFOW si; PROCESS_INFORMATION pi;
        ZeroMemory(&si, sizeof si); si.cb = sizeof si;
        if (!CreateProcessW(argv[1], NULL, NULL, NULL, FALSE, HIGH_PRIORITY_CLASS, NULL, dir, &si, &pi)) return 1;
        pid = pi.dwProcessId;
        SetPriorityClass(pi.hProcess, HIGH_PRIORITY_CLASS); CloseHandle(pi.hThread); CloseHandle(pi.hProcess);
    }

    ULONGLONG start = GetTickCount64(), ready = 0, checked = 0;
    BOOL alive = TRUE;
    for (;;) {
        ULONGLONG now = GetTickCount64();
        windows_bars(pid, FALSE);
        if (now - checked >= 250) {
            checked = now;
            DWORD p = retrobar_pid();
            if (!p) { alive = FALSE; break; }
            pid = p;
            if (!ready) { struct look l = { pid, FALSE }; EnumWindows(look_bar, (LPARAM)&l); if (l.found) ready = now; }
        }
        // Une fois la barre XP affichee, reste 15 s de plus : Windows peut encore montrer la sienne.
        if (ready && now - ready > 15000) break;
        if (!ready && now - start > 45000) { alive = FALSE; break; }
        Sleep(ready ? 50 : 8);
    }
    if (!alive) windows_bars(retrobar_pid(), TRUE);
    return alive ? 0 : 1;
}
