/* Lanceur Windows de Forex Signal Intelligence : demarre runtime\pythonw.exe app\main.py et propage code de sortie et arguments. */
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR args, int show) {
    wchar_t dir[MAX_PATH], py[MAX_PATH + 40], script[MAX_PATH + 40], cmd[8192];
    (void)inst; (void)prev; (void)show;
    if (!GetModuleFileNameW(NULL, dir, MAX_PATH)) return 10;
    wchar_t *slash = wcsrchr(dir, L'\\');
    if (slash) *slash = 0;
    swprintf(py, MAX_PATH + 40, L"%ls\\runtime\\pythonw.exe", dir);
    swprintf(script, MAX_PATH + 40, L"%ls\\app\\main.py", dir);
    if (GetFileAttributesW(py) == INVALID_FILE_ATTRIBUTES || GetFileAttributesW(script) == INVALID_FILE_ATTRIBUTES) {
        MessageBoxW(NULL, L"Installation incomplete : les dossiers 'runtime' et 'app' doivent rester a cote de ForexSignalIntelligence.exe.",
                    L"Forex Signal Intelligence", MB_ICONERROR);
        return 11;
    }
    if (args && args[0]) AttachConsole(ATTACH_PARENT_PROCESS); /* --diagnostic / --backtest : la sortie va dans la console appelante */
    swprintf(cmd, 8192, L"\"%ls\" \"%ls\" %ls", py, script, args ? args : L"");
    SetCurrentDirectoryW(dir);
    STARTUPINFOW si; PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof si); si.cb = sizeof si;
    ZeroMemory(&pi, sizeof pi);
    if (!CreateProcessW(py, cmd, NULL, NULL, TRUE, 0, NULL, dir, &si, &pi)) {
        MessageBoxW(NULL, L"Impossible de demarrer le moteur Python embarque.", L"Forex Signal Intelligence", MB_ICONERROR);
        return 12;
    }
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 0; GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hProcess); CloseHandle(pi.hThread);
    return (int)code;
}
