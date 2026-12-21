#define _GNU_SOURCE
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <limits.h>
#include <signal.h>
#include <sys/types.h>
#include <sys/wait.h>

static pid_t child_pid = 0;

/* Wait for exactly one pid.  Only EINTR may be retried; ECHILD/EINVAL and
 * every other error terminate the loop instead of spinning forever (M-8). */
static int wait_for_pid(pid_t pid, int *status_out) {
    int status = 0;
    for (;;) {
        pid_t rc = waitpid(pid, &status, 0);
        if (rc == pid) {
            if (status_out) *status_out = status;
            return 0;
        }
        if (rc < 0 && errno == EINTR) {
            continue;
        }
        return -1;
    }
}

static void cleanup_handler(int sig) {
    if (child_pid > 0) {
        kill(child_pid, SIGTERM);
        int status = 0;
        (void)wait_for_pid(child_pid, &status);
    }
    _exit(128 + sig);
}

/* Build "<dir>/<suffix>" and fail cleanly on truncation. */
static int join_path(char *out, size_t out_size, const char *dir,
                     const char *suffix) {
    int written = snprintf(out, out_size, "%s/%s", dir, suffix);
    if (written < 0 || (size_t)written >= out_size) {
        fprintf(stderr,
                "[Anomaly Studio] Installation path is too long for the launcher "
                "(limit %zu bytes).\n", out_size - 1);
        return -1;
    }
    return 0;
}

/* Open the URL without leaving a zombie or blocking server startup: the
 * intermediate child exits immediately and the xdg-open grandchild is
 * reparented to init/subreaper. */
static void spawn_browser_opener(const char *url) {
    pid_t opener = fork();
    if (opener < 0) {
        return;
    }
    if (opener == 0) {
        pid_t grandchild = fork();
        if (grandchild == 0) {
            execlp("xdg-open", "xdg-open", url, (char *)NULL);
            _exit(127);
        }
        _exit(grandchild < 0 ? 1 : 0);
    }
    int status = 0;
    (void)wait_for_pid(opener, &status);
}

int main(int argc, char **argv) {
    char exe_path[PATH_MAX];
    ssize_t len = readlink("/proc/self/exe", exe_path, sizeof(exe_path) - 1);
    if (len < 0) {
        perror("readlink");
        return 1;
    }
    if ((size_t)len >= sizeof(exe_path) - 1) {
        fprintf(stderr, "[Anomaly Studio] Executable path is too long.\n");
        return 1;
    }
    exe_path[len] = '\0';
    char *slash = strrchr(exe_path, '/');
    if (slash) *slash = '\0';

    if (chdir(exe_path) != 0) {
        perror("chdir");
        return 1;
    }

    setenv("ANOMALY_STUDIO_ROOT", exe_path, 1);

    int force_web = 0;
    const char *self_test_arg = NULL;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--web") == 0 || strcmp(argv[i], "--dev") == 0 || strcmp(argv[i], "--127") == 0) {
            force_web = 1;
        } else if (strncmp(argv[i], "--self-test-ms=", 15) == 0) {
            self_test_arg = argv[i];
        }
    }

    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = cleanup_handler;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);

    int has_display = (getenv("DISPLAY") != NULL || getenv("WAYLAND_DISPLAY") != NULL);

    if (!force_web && has_display) {
        printf("[Anomaly Studio] Launching Native Desktop Application (anomaly://studio/ In-Process, 0 network ports)...\n");
        printf("[Anomaly Studio] Tip: Pass '--web' or '--dev' to run the 127.0.0.1:8780 Dev/Debug & macOS Web Server edition.\n");
        fflush(stdout);

        char native_script[PATH_MAX + 64];
        if (join_path(native_script, sizeof(native_script), exe_path,
                      "backend/native_desktop_app.py") != 0) {
            return 1;
        }
        if (self_test_arg) {
            execlp("python3", "python3", native_script, self_test_arg, NULL);
        } else {
            execlp("python3", "python3", native_script, NULL);
        }
        if (errno == ENOENT) {
            fprintf(stderr,
                    "[Anomaly Studio] python3 was not found in PATH. "
                    "Install Python >= 3.10 or run the archive from an "
                    "environment that provides python3.\n");
        } else {
            perror("execlp native_desktop_app.py");
        }
        return 1;
    }

    const char *port = getenv("ANOMALY_STUDIO_PORT");
    if (!port || !*port) {
        port = "8780";
        setenv("ANOMALY_STUDIO_PORT", port, 1);
    }

    printf("[Anomaly Studio] Starting Dev/Web Server Edition at http://127.0.0.1:%s ...\n", port);
    fflush(stdout);

    child_pid = fork();
    if (child_pid < 0) {
        perror("fork");
        return 1;
    }
    if (child_pid == 0) {
        char srv_script[PATH_MAX + 64];
        if (join_path(srv_script, sizeof(srv_script), exe_path,
                      "backend/server.py") != 0) {
            _exit(1);
        }
        execlp("python3", "python3", srv_script, NULL);
        if (errno == ENOENT) {
            fprintf(stderr,
                    "[Anomaly Studio] python3 was not found in PATH. "
                    "Install Python >= 3.10 and try again.\n");
        } else {
            perror("execlp python3");
        }
        _exit(1);
    }

    usleep(900000);
    if (has_display) {
        char url[160];
        int written = snprintf(url, sizeof(url), "http://127.0.0.1:%s", port);
        if (written > 0 && (size_t)written < sizeof(url)) {
            spawn_browser_opener(url);
        }
    }

    int status = 0;
    if (wait_for_pid(child_pid, &status) != 0) {
        perror("waitpid");
        return 1;
    }
    child_pid = 0;
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    if (WIFSIGNALED(status)) return 128 + WTERMSIG(status);
    return 1;
}
