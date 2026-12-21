#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>

#ifdef _MSC_VER
#pragma comment(lib, "ws2_32.lib")
#endif

#define LAUNCHER_CMD_CAP 32768

static int show_error(const char *message) {
    MessageBoxA(NULL, message, "Anomaly Studio", MB_OK | MB_ICONERROR);
    return 1;
}

/* Wait until the server either accepts TCP connections on 127.0.0.1:port
 * or exits.  Returns 1 when the port is reachable, 0 on process exit,
 * -1 when the deadline expires. */
static int wait_for_server_ready(HANDLE process, const char *port,
                                 DWORD timeout_ms) {
    ULONGLONG start = GetTickCount64();
    while (GetTickCount64() - start < timeout_ms) {
        DWORD exit_code = 0;
        if (process && GetExitCodeProcess(process, &exit_code)
                && exit_code != STILL_ACTIVE) {
            return 0;
        }
        WSADATA wsa;
        if (WSAStartup(MAKEWORD(2, 2), &wsa) == 0) {
            SOCKET sock = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
            if (sock != INVALID_SOCKET) {
                struct sockaddr_in addr;
                ZeroMemory(&addr, sizeof(addr));
                addr.sin_family = AF_INET;
                addr.sin_port = htons((u_short)atoi(port));
                addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
                int connected = connect(sock, (struct sockaddr *)&addr,
                                        sizeof(addr)) == 0;
                closesocket(sock);
                WSACleanup();
                if (connected) return 1;
            } else {
                WSACleanup();
            }
        }
        Sleep(100);
    }
    return -1;
}

int WINAPI WinMain(HINSTANCE hInst, HINSTANCE hPrev, LPSTR lpCmd, int nShow) {
    (void)hInst;
    (void)hPrev;
    (void)lpCmd;
    (void)nShow;

    char exePath[MAX_PATH];
    DWORD pathLen = GetModuleFileNameA(NULL, exePath, MAX_PATH);
    if (pathLen == 0 || pathLen >= MAX_PATH) {
        return show_error("Anomaly Studio could not determine its installation path (path empty or too long). Please extract the archive to a shorter folder path.");
    }
    char *lastSlash = strrchr(exePath, '\\');
    if (!lastSlash) {
        return show_error("Anomaly Studio installation path is invalid.");
    }
    *lastSlash = '\0';

    if (!SetCurrentDirectoryA(exePath)) {
        return show_error("Anomaly Studio could not enter its installation directory.");
    }
    SetEnvironmentVariableA("ANOMALY_STUDIO_ROOT", exePath);
    if (!GetEnvironmentVariableA("ANOMALY_STUDIO_PORT", NULL, 0)) {
        SetEnvironmentVariableA("ANOMALY_STUDIO_PORT", "8780");
    }
    SetEnvironmentVariableA("PYTHONUTF8", "1");

    char cmdLine[LAUNCHER_CMD_CAP];
    int written = snprintf(
        cmdLine, sizeof(cmdLine),
        "\"%s\\python\\pythonw.exe\" \"%s\\backend\\server.py\"",
        exePath, exePath);
    if (written < 0 || (size_t)written >= sizeof(cmdLine)) {
        return show_error("Anomaly Studio installation path is too long for the Windows launcher.");
    }

    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESHOWWINDOW;
    si.wShowWindow = SW_HIDE;
    ZeroMemory(&pi, sizeof(pi));

    if (!CreateProcessA(NULL, cmdLine, NULL, NULL, FALSE, CREATE_NO_WINDOW,
                        NULL, exePath, &si, &pi)) {
        written = snprintf(cmdLine, sizeof(cmdLine),
                           "python \"%s\\backend\\server.py\"", exePath);
        if (written < 0 || (size_t)written >= sizeof(cmdLine)) {
            return show_error("Anomaly Studio command line is too long for the Windows launcher.");
        }
        if (!CreateProcessA(NULL, cmdLine, NULL, NULL, FALSE, CREATE_NO_WINDOW,
                            NULL, exePath, &si, &pi)) {
            return show_error("Anomaly Studio could not start its embedded Python runtime. Please extract the complete Windows archive and try again.");
        }
    }

    /* Tie the server lifetime to this launcher process via a Job Object:
     * if the launcher exits (normally or via Task Manager), Windows kills
     * the hidden server too instead of leaving an orphan holding the port. */
    HANDLE job = CreateJobObjectA(NULL, NULL);
    int jobAssigned = 0;
    if (job) {
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits;
        ZeroMemory(&limits, sizeof(limits));
        limits.BasicLimitInformation.LimitFlags =
            JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if (SetInformationJobObject(job, JobObjectExtendedLimitInformation,
                                    &limits, sizeof(limits))) {
            if (AssignProcessToJobObject(job, pi.hProcess)) {
                jobAssigned = 1;
            }
        }
    }

    char port[16] = "8780";
    GetEnvironmentVariableA("ANOMALY_STUDIO_PORT", port, sizeof(port));
    int ready = wait_for_server_ready(pi.hProcess, port, 15000);
    if (ready == 0) {
        if (job) CloseHandle(job);
        if (pi.hProcess) CloseHandle(pi.hProcess);
        if (pi.hThread) CloseHandle(pi.hThread);
        return show_error("Anomaly Studio server exited during startup. Please check the installation and try again.");
    }

    char url[160];
    written = snprintf(url, sizeof(url), "http://127.0.0.1:%s", port);
    if (written > 0 && (size_t)written < sizeof(url)) {
        ShellExecuteA(NULL, "open", url, NULL, NULL, SW_SHOWNORMAL);
    }

    if (ready < 0) {
        MessageBoxA(NULL,
                    "Anomaly Studio server did not become ready within 15 seconds. "
                    "The browser was opened anyway; check the log or retry.",
                    "Anomaly Studio", MB_OK | MB_ICONWARNING);
    }

    /* Keep the launcher alive as supervisor.  When the server exits, the
     * launcher returns its exit code; closing the job handle (or killing
     * this process) terminates the hidden server as well. */
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD exitCode = 0;
    GetExitCodeProcess(pi.hProcess, &exitCode);
    if (pi.hThread) CloseHandle(pi.hThread);
    if (pi.hProcess) CloseHandle(pi.hProcess);
    if (job) CloseHandle(job);
    (void)jobAssigned;
    return (int)exitCode;
}
