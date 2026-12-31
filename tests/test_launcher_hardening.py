import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "launch_anomaly_studio.sh"

# A real HTTP server in a separate OS process: the launcher must leave it
# alive when the port is already taken (it used to kill the port holder).
_FOREIGN_SERVER = r'''
import http.server
import socketserver
import sys


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


with Server(("127.0.0.1", 0), Handler) as httpd:
    print(httpd.server_address[1], flush=True)
    httpd.serve_forever()
'''


def _start_foreign_server():
    """Start a real server in a separate process and return (proc, port)."""
    proc = subprocess.Popen(
        [sys.executable, "-c", _FOREIGN_SERVER],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    line = proc.stdout.readline()
    if not line.strip():
        proc.kill()
        raise AssertionError(f"foreign server failed to start: {proc.stderr.read()}")
    port = int(line.strip())
    deadline = time.time() + 5
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=0.5) as resp:
                if resp.status == 200:
                    return proc, port
        except OSError:
            time.sleep(0.05)
    proc.kill()
    raise AssertionError("foreign server did not become ready")


def _stop_process(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    for stream in (proc.stdout, proc.stderr):
        if stream is not None:
            stream.close()


def _http_status(port, timeout=2):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=timeout) as resp:
            return resp.status
    except OSError:
        return None


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _clean_env():
    env = os.environ.copy()
    # The launcher may try to open a browser on success; keep the test hermetic.
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    return env


class LauncherHardeningTests(unittest.TestCase):
    def test_shell_launcher_never_kills_foreign_port_process(self):
        text = (ROOT / "launch_anomaly_studio.sh").read_text(encoding="utf-8")
        self.assertNotIn("fuser -k", text)
        self.assertIn("already in use", text)
        self.assertIn("did not become ready", text)

    def test_linux_launcher_propagates_child_exit_and_avoids_system(self):
        text = (ROOT / "tools/native_launcher_linux64.c").read_text(encoding="utf-8")
        self.assertNotIn("system(", text)
        self.assertIn("WEXITSTATUS", text)
        self.assertIn("128 + sig", text)

    def test_windows_launcher_reports_startup_failure(self):
        text = (ROOT / "tools/native_launcher_win64.c").read_text(encoding="utf-8")
        self.assertIn("MessageBoxA", text)
        self.assertIn("STILL_ACTIVE", text)

    def test_batch_launcher_checks_exe_exists(self):
        data = (ROOT / "launch_anomaly_studio.bat").read_bytes()
        self.assertIn(b"if not exist", data)
        self.assertIn(b"\r\n", data)


@unittest.skipUnless(
    shutil.which("bash") and shutil.which("curl") and shutil.which("python3"),
    "bash launcher test needs bash, curl and python3",
)
class LauncherBehaviourTests(unittest.TestCase):
    """Executed behaviour for the launcher fixes (not source greps)."""

    def test_port_in_use_does_not_kill_foreign_process(self):
        foreign, port = _start_foreign_server()
        self.addCleanup(_stop_process, foreign)
        env = _clean_env()
        env["ANOMALY_STUDIO_PORT"] = str(port)
        proc = subprocess.run(
            ["bash", str(LAUNCHER)],
            capture_output=True, text=True, timeout=20, env=env,
        )
        output = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 1, output)
        self.assertIn("already in use", output)
        self.assertIn("not killing the foreign process", output)
        # The foreign server must still be alive and serving: the launcher
        # must not have killed the process bound to the port.
        self.assertEqual(_http_status(port), 200,
                         "launcher stopped the foreign process on the port")
        self.assertIsNone(foreign.poll(), "foreign server exited unexpectedly")

    def test_startup_failure_exits_without_leaving_a_listener(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "backend").mkdir()
            (root / "backend" / "server.py").write_text(
                "import sys\n"
                "sys.stderr.write('fake backend: deliberate startup failure\\n')\n"
                "sys.exit(3)\n",
                encoding="utf-8",
            )
            launcher = root / "launch_anomaly_studio.sh"
            shutil.copy2(LAUNCHER, launcher)
            launcher.chmod(0o755)
            env = _clean_env()
            env["ANOMALY_STUDIO_PORT"] = str(_free_port())
            proc = subprocess.run(
                ["bash", str(launcher)],
                capture_output=True, text=True, timeout=20, env=env,
            )
            output = proc.stdout + proc.stderr
            self.assertEqual(proc.returncode, 1, output)
            self.assertIn("server exited during startup", output)
            self.assertIsNone(
                _http_status(int(env["ANOMALY_STUDIO_PORT"])),
                "launcher left a listener behind after startup failure",
            )

    def test_success_path_starts_backend_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "backend").mkdir()
            (root / "backend" / "server.py").write_text(
                "import http.server\n"
                "import socketserver\n"
                "import sys\n"
                "from pathlib import Path\n"
                "\n"
                "class Handler(http.server.BaseHTTPRequestHandler):\n"
                "    def do_GET(self):\n"
                "        body = b'ok'\n"
                "        self.send_response(200)\n"
                "        self.send_header('Content-Type', 'text/plain')\n"
                "        self.send_header('Content-Length', str(len(body)))\n"
                "        self.end_headers()\n"
                "        self.wfile.write(body)\n"
                "\n"
                "    def log_message(self, *args):\n"
                "        pass\n"
                "\n"
                "\n"
                "class Server(socketserver.ThreadingTCPServer):\n"
                "    allow_reuse_address = True\n"
                "    daemon_threads = True\n"
                "\n"
                "port = int(sys.argv[sys.argv.index('--port') + 1])\n"
                "Path('.studio_cache').mkdir(exist_ok=True)\n"
                "Path('.studio_cache/backend.pid').write_text(str(__import__('os').getpid()))\n"
                "with Server(('127.0.0.1', port), Handler) as httpd:\n"
                "    httpd.serve_forever()\n",
                encoding="utf-8",
            )
            launcher = root / "launch_anomaly_studio.sh"
            shutil.copy2(LAUNCHER, launcher)
            launcher.chmod(0o755)
            # Retry a few times if the chosen free port is grabbed between
            # the probe and the fake backend binding it.
            last_output = ""
            env = None
            for _ in range(3):
                env = _clean_env()
                env["ANOMALY_STUDIO_PORT"] = str(_free_port())
                proc = subprocess.run(
                    ["bash", str(launcher)],
                    capture_output=True, text=True, timeout=20, env=env,
                )
                last_output = proc.stdout + proc.stderr
                if proc.returncode == 0:
                    break
            else:
                self.fail(f"launcher did not reach the ready path:\n{last_output}")
            self.assertIn("Server ready", last_output)
            self.assertEqual(_http_status(int(env["ANOMALY_STUDIO_PORT"])), 200)
            self.assertTrue((root / ".studio_cache" / "server.pid").is_file())
            pid_file = root / ".studio_cache" / "backend.pid"
            self.assertTrue(pid_file.is_file())
            pid = int(pid_file.read_text(encoding="utf-8").strip())
            # Clean up the detached fake backend so the suite leaves no process.
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                pass
            else:
                os.kill(pid, 15)
                deadline = time.time() + 5
                while time.time() < deadline:
                    try:
                        os.kill(pid, 0)
                    except ProcessLookupError:
                        break
                    time.sleep(0.05)
                else:
                    os.kill(pid, 9)


if __name__ == "__main__":
    unittest.main()