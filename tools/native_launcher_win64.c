#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>

int WINAPI WinMain(HINSTANCE hInst, HINSTANCE hPrev, LPSTR lpCmd, int nShow) {
    char exePath[MAX_PATH];
    GetModuleFileNameA(NULL, exePath, MAX_PATH);
    char *lastSlash = strrchr(exePath, '\\');
    if (lastSlash) *lastSlash = '\0';

    SetCurrentDirectoryA(exePath);
    SetEnvironmentVariableA("ANOMALY_STUDIO_ROOT", exePath);
    if (!GetEnvironmentVariableA("ANOMALY_STUDIO_PORT", NULL, 0)) SetEnvironmentVariableA("ANOMALY_STUDIO_PORT", "8780");
    SetEnvironmentVariableA("PYTHONUTF8", "1");

    char cmdLine[MAX_PATH * 2];
    snprintf(cmdLine, sizeof(cmdLine), "\"%s\\python\\pythonw.exe\" \"%s\\backend\\server.py\"", exePath, exePath);

    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESHOWWINDOW;
    si.wShowWindow = SW_HIDE;
    ZeroMemory(&pi, sizeof(pi));

    if (!CreateProcessA(NULL, cmdLine, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, exePath, &si, &pi)) {
        snprintf(cmdLine, sizeof(cmdLine), "python \"%s\\backend\\server.py\"", exePath);
        if (!CreateProcessA(NULL, cmdLine, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, exePath, &si, &pi)) {
            MessageBoxA(NULL, "Anomaly Studio could not start its embedded Python runtime. Please extract the complete Windows archive and try again.", "Anomaly Studio", MB_OK | MB_ICONERROR);
            return 1;
        }
    }

    Sleep(1200);
    DWORD exitCode = 0;
    if (pi.hProcess && GetExitCodeProcess(pi.hProcess, &exitCode) && exitCode != STILL_ACTIVE) {
        MessageBoxA(NULL, "Anomaly Studio server exited during startup. Please check the installation and try again.", "Anomaly Studio", MB_OK | MB_ICONERROR);
        CloseHandle(pi.hProcess);
        CloseHandle(pi.hThread);
        return 1;
    }
    char port[16] = "8780";
    GetEnvironmentVariableA("ANOMALY_STUDIO_PORT", port, sizeof(port));
    char url[128];
    snprintf(url, sizeof(url), "http://127.0.0.1:%s", port);
    ShellExecuteA(NULL, "open", url, NULL, NULL, SW_SHOWNORMAL);
    if (pi.hProcess) {
        CloseHandle(pi.hProcess);
        CloseHandle(pi.hThread);
    }
    return 0;
}
