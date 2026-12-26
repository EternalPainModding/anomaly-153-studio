#!/usr/bin/env python3
"""
Deterministic Standalone Release Builder & Archive Verifier
for S.T.A.L.K.E.R. Anomaly 1.5.3 Studio (Author: EternalPain).

Hardening (Phase 1.6): the package content is an ALLOWLIST of git-tracked
files plus the explicitly named launcher/runtime binaries. Untracked
working-tree data (index/spawns_parsed/, local settings, caches, user
projects) is never packed. Paket U: the archive is a slim end-user
package -- dev-only tracked files (tests/, .github/, the internal
audit/checklist docs, the release builder/gate itself, bench/DLL-build
tools) and the other platform's launcher/native libs are excluded;
docs/PLAYTEST.md and tools/build_promzone_base.py stay because the
playtest guide needs them. Archives are written deterministically
(normalised mtimes/owners, SOURCE_DATE_EPOCH honoured) to temp files and
atomically renamed over the previous release only after both built.
Nothing outside the releases directory is deleted or overwritten - the
old "sync to ~/Desktop by rmtree" step is gone.
"""
from __future__ import annotations
from pathlib import Path
import gzip
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_root import get_studio_root  # noqa: E402
from release_policy import (  # noqa: E402
    FALLBACK_SKIP_DIRS,
    FALLBACK_SKIP_FILES,
    FALLBACK_SKIP_PREFIXES,
    FORBIDDEN_SUBSTRINGS,
    GAME_ASSET_EXTS,
)

ROOT = get_studio_root()
RELEASES_DIR = ROOT / "exports" / "releases"
VERSION = "v0.2.0-alpha"

LINUX_TAR_NAME = f"Anomaly_Studio_{VERSION}_Linux_x86_64.tar.gz"
WINDOWS_ZIP_NAME = f"Anomaly_Studio_{VERSION}_Windows_x86_64.zip"

CLEAN_DEFAULT_SETTINGS = {
    "anomaly_path": "",
    "mo2_path": "",
    "addons_input_path": "./addons_input",
    "mods_output_path": "./exports",
    "active_project": "default",
    "language": "en",
    "autosave_interval_sec": 15,
    "strict_db0_only": True,
    "first_run_completed": False,
    "theme": "stalker-dark",
    "autosave_enabled": True,
    "setup_completed": False,
}


def compile_linux_launcher(out_bin: Path, root: Path = ROOT) -> Path:
    c_src = root / "tools" / "native_launcher_linux64.c"
    if c_src.is_symlink() or not c_src.is_file():
        raise RuntimeError(f"Missing Linux launcher source: {c_src}")
    if os.name == "nt":
        raise RuntimeError(
            "Linux launcher must be compiled on Linux (gcc would "
            "produce a Windows binary here)")
    out_bin.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["gcc", "-O2", "-s", str(c_src), "-o", str(out_bin)], check=True)
    out_bin.chmod(0o755)
    return out_bin


def _source_date_epoch() -> int:
    raw = os.environ.get("SOURCE_DATE_EPOCH", "")
    try:
        return max(0, int(raw)) if raw else 0
    except ValueError:
        return 0


def _reject_symlinks(tree: Path, what: str) -> None:
    for item in tree.rglob("*"):
        if item.is_symlink():
            raise RuntimeError(f"Refusing to package symlink in {what}: {item}")


def write_tar_gz_deterministic(stage_root: Path, out_path: Path) -> None:
    """tar.gz with normalised metadata: same stage -> same bytes."""
    epoch = _source_date_epoch()
    with out_path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw,
                           compresslevel=6, mtime=epoch) as gz:
            with tarfile.open(fileobj=gz, mode="w") as tf:
                for item in sorted(stage_root.rglob("*")):
                    arc = "AnomalyStudio/" + item.relative_to(stage_root).as_posix()
                    info = tf.gettarinfo(str(item), arcname=arc)
                    info.mtime = epoch
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    info.mode = 0o755 if (item.is_dir() or os.access(item, os.X_OK)) else 0o644
                    if item.is_dir():
                        tf.addfile(info)
                    elif item.is_file() and not item.is_symlink():
                        with item.open("rb") as fh:
                            tf.addfile(info, fh)
                    else:
                        raise RuntimeError(f"Refusing to package non-regular file: {item}")


def write_zip_deterministic(stage_root: Path, out_path: Path) -> None:
    epoch = _source_date_epoch()
    # ZIP timestamps cannot predate 1980; clamp instead of crashing.
    import time as _time
    date_time = _time.gmtime(max(epoch, 315532800))[:6]
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as zf:
        for item in sorted(stage_root.rglob("*")):
            if item.is_dir():
                continue
            if item.is_symlink() or not item.is_file():
                raise RuntimeError(f"Refusing to package non-regular file: {item}")
            arc = "AnomalyStudio/" + item.relative_to(stage_root).as_posix()
            info = zipfile.ZipInfo(arc, date_time=date_time)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if os.access(item, os.X_OK) else 0o644) << 16
            zf.writestr(info, item.read_bytes())


def _safe_extract_tar(archive: Path, dest: Path) -> None:
    dest_resolved = dest.resolve()
    with tarfile.open(archive, "r:gz") as tf:
        for member in tf.getmembers():
            target = (dest_resolved / member.name).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise RuntimeError(f"Archive member escapes destination: {member.name}")
            if member.islnk() or member.issym():
                raise RuntimeError(f"Archive contains a link member: {member.name}")
        tf.extractall(dest_resolved)  # members validated above


def _safe_extract_zip(archive: Path, dest: Path) -> None:
    dest_resolved = dest.resolve()
    with zipfile.ZipFile(archive, "r") as zf:
        for info in zf.infolist():
            target = (dest_resolved / info.filename).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise RuntimeError(f"Archive member escapes destination: {info.filename}")
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise RuntimeError(f"Archive contains a symlink member: {info.filename}")
        zf.extractall(dest_resolved)  # members validated above


# Paket U: tracked but dev-only -- never in the end-user archive.
# (tests/ alone was 48 files / ~0.5 MB in the Paket T archive, plus
# .github/, the internal audit + release checklist, and the release
# builder/gate themselves.)  Kept on purpose: docs/PLAYTEST.md,
# docs/promzone-base.md, tools/build_promzone_base.py (playtest step),
# cli/anomaly_db_tool.py (user-facing .db0 tool), native launcher
# sources (provenance for the shipped binaries).
DEV_ONLY_PREFIXES = ("tests/", ".github/")
DEV_ONLY_FILES = {
    ".gitignore",
    "docs/AUDIT.md",
    "docs/CODE_REVIEW.md",
    "docs/RELEASE_CHECKLIST.md",
    "cli/build_releases.py",
    "cli/release_gate_check.py",
    "cli/release_policy.py",
    "tools/bench_payload_compression.py",
    "tools/build_fast_cform.py",
    "tools/build_windows_launcher.py",
    "tools/prepare_win_runtime.py",
}
# The other platform's launcher/native libs do not ship either.
PLATFORM_EXCLUDES = {
    "linux": {"launch_anomaly_studio.bat", "backend/fast_cform.dll"},
    "windows": {"launch_anomaly_studio.sh", "backend/libfast_cform.so",
                "backend/native/libxr_unpack.so"},
}


def _is_dev_only(rel: str, target: str | None = None) -> bool:
    if rel in DEV_ONLY_FILES or rel.startswith(DEV_ONLY_PREFIXES):
        return True
    return target is not None and rel in PLATFORM_EXCLUDES.get(target, ())


def list_source_files(root: Path = ROOT) -> list[str]:
    """Return repo-relative source paths for packaging/static gating.

    Uses ``git ls-files`` when available (the authoritative allowlist:
    untracked runtime data is never included).  In a source tarball or
    export without ``.git`` (or without a git binary) this falls back to
    a deterministic directory walk that skips runtime/cache directories
    instead of crashing with an opaque CalledProcessError/FileNotFoundError.
    """
    try:
        out = subprocess.check_output(
            ["git", "ls-files"], cwd=root, text=True,
            encoding="utf-8", errors="replace")
        return [line for line in out.splitlines() if line]
    except (OSError, subprocess.SubprocessError):
        pass
    root_path = Path(root)
    skip_parts = {part for part in FALLBACK_SKIP_DIRS if "/" not in part}
    files: list[str] = []
    for path in sorted(root_path.rglob("*")):
        try:
            rel = path.relative_to(root_path).as_posix()
        except ValueError:
            continue
        parts = Path(rel).parts
        if any(part in skip_parts for part in parts[:-1]):
            continue
        if any(rel == skipped or rel.startswith(skipped + "/")
               for skipped in FALLBACK_SKIP_DIRS if "/" in skipped):
            continue
        if rel in FALLBACK_SKIP_FILES or rel.startswith(FALLBACK_SKIP_PREFIXES):
            continue
        if path.suffix.lower() == ".pyc":
            continue
        if path.is_file() or path.is_symlink():
            files.append(rel)
    return files


def populate_common_tree(stage_root: Path, root: Path = ROOT,
                         target: str | None = None) -> None:
    """Stage ONLY git-tracked files (allowlist) + clean default settings.

    Untracked data is never copied: no index/spawns_parsed/ (derived
    from game data), no local settings, no caches, no user projects.
    Dev-only tracked files (Paket U, see DEV_ONLY_*) and the other
    platform's launcher/libs are excluded for *target*.
    Tracked symlinks are refused - copy2 would follow them and pack
    whatever they point at.
    """
    stage_root.mkdir(parents=True, exist_ok=True)
    tracked = list_source_files(root)
    root_resolved = root.resolve()
    for rel in tracked:
        if _is_dev_only(rel, target):
            continue
        rel_path = Path(rel)
        if rel_path.is_absolute() or ".." in rel_path.parts:
            raise RuntimeError(f"Refusing tracked path escaping repo: {rel}")
        src = root / rel
        if src.is_symlink():
            raise RuntimeError(f"Refusing to package tracked symlink: {rel}")
        if not src.is_file():
            continue
        if root_resolved not in src.resolve().parents:
            raise RuntimeError(f"Refusing tracked file outside repo: {rel}")
        dst = stage_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    # Clean default settings; a tracked/local settings file must never
    # leak machine paths into the release.
    cfg_dir = stage_root / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "studio_settings.json").write_text(
        json.dumps(CLEAN_DEFAULT_SETTINGS, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    local_cfg = cfg_dir / "studio_settings.local.json"
    if local_cfg.exists():
        local_cfg.unlink()

    # Empty runtime directories expected by the standalone install.
    for empty_dir in ("exports", "addons_input", ".studio_cache", "_tex_cache", "projects/default/gamedata"):
        (stage_root / empty_dir).mkdir(parents=True, exist_ok=True)



_COMMON_REQUIRED = [
    "backend/server.py",
    "backend/native_desktop_app.py",
    "frontend/index.html",
    "frontend/studio_utils.js",
    "frontend/studio_history.js",
    "frontend/studio_pro_tabs.js",
    "frontend/studio_v010_alpha.js",
    "frontend/studio_segment_nav.js",
    "frontend/vendor/three.min.js",
    "frontend/vendor/OrbitControls.js",
    "frontend/vendor/TransformControls.js",
    "backend/studio_context.py",
    "backend/texture_pipeline.py",
    "backend/ogf_geometry.py",
    "backend/cform_service.py",
    "backend/level_geometry.py",
    "backend/ai_graph.py",
    "backend/play_in_engine.py",
    "index/verified_spawn_catalog.json",
    "config/studio_settings.json",
    "README.md",
    "docs/PLAYTEST.md",
    "backend/graph_persistence.py",
    "backend/quest_pin_schema.py",
    "backend/config_index_service.py",
    "frontend/studio_quest_wire.js",
    "frontend/payload_decode.js",
    "frontend/vendor/LICENSE",
    "LICENSE",
    "NOTICE",
]

REQUIRED_LINUX = [
    "AnomalyStudio",
    "launch_anomaly_studio.sh",
    "start_studio.sh",
    "backend/libfast_cform.so",
    "backend/native/libxr_unpack.so",
    "index/ltx_sections_index.json",
    "index/game_graph_gvids.json",
] + _COMMON_REQUIRED

REQUIRED_WINDOWS = [
    "AnomalyStudio.exe",
    "launch_anomaly_studio.bat",
    "AnomalyStudio.bat",
    "python/python.exe",
    "python/pythonw.exe",
    "python/python311.dll",
    "python/Lib/site-packages/PIL/_imaging.cp311-win_amd64.pyd",
    "backend/fast_cform.dll",
] + _COMMON_REQUIRED


def _build_targets(targets, root: Path, releases_dir: Path) -> dict:
    """Build the requested archives ("linux"/"windows") atomically.

    Paket T: a Linux archive must be buildable on a machine without the
    Windows launcher/embedded runtime (and vice versa).  All requested
    archives are built into temp files first and only then renamed over
    the previous ones, so a failed build never leaves a half-written
    archive where a good one used to be.
    """
    releases_dir.mkdir(parents=True, exist_ok=True)
    names = {"linux": LINUX_TAR_NAME, "windows": WINDOWS_ZIP_NAME}
    win_exe = root / "AnomalyStudio.exe"
    win_bat = root / "launch_anomaly_studio.bat"
    win_py = root / "tools" / "win_runtime" / "python"
    if "windows" in targets:
        if win_exe.is_symlink() or not win_exe.is_file():
            raise RuntimeError(f"Missing Windows launcher binary: {win_exe}")
        if not win_py.is_dir() or not (win_py / "pythonw.exe").is_file():
            raise RuntimeError(
                f"Missing Windows embedded Python runtime: {win_py}")
        _reject_symlinks(win_py, "Windows embedded Python runtime")

    tmps = {t: releases_dir / (names[t] + ".tmp") for t in targets}
    try:
        with tempfile.TemporaryDirectory(prefix="anomaly_studio_pkg_") as tmp:
            tmp_p = Path(tmp)
            if "linux" in targets:
                lin_stage = tmp_p / "linux" / "AnomalyStudio"
                populate_common_tree(lin_stage, root=root, target="linux")
                compile_linux_launcher(lin_stage / "AnomalyStudio", root=root)
                (lin_stage / "launch_anomaly_studio.sh").chmod(0o755)
                shutil.copy2(lin_stage / "launch_anomaly_studio.sh",
                             lin_stage / "start_studio.sh")
                (lin_stage / "start_studio.sh").chmod(0o755)
                write_tar_gz_deterministic(lin_stage, tmps["linux"])
            if "windows" in targets:
                win_stage = tmp_p / "windows" / "AnomalyStudio"
                populate_common_tree(win_stage, root=root, target="windows")
                shutil.copy2(win_exe, win_stage / "AnomalyStudio.exe")
                if win_bat.is_file() and not win_bat.is_symlink():
                    shutil.copy2(win_bat, win_stage / "launch_anomaly_studio.bat")
                    shutil.copy2(win_bat, win_stage / "AnomalyStudio.bat")
                shutil.copytree(win_py, win_stage / "python")
                write_zip_deterministic(win_stage, tmps["windows"])
        out = {}
        for t in targets:
            dest = releases_dir / names[t]
            os.replace(tmps[t], dest)
            out[t] = dest
        return out
    except BaseException:
        for tmp_file in tmps.values():
            try:
                tmp_file.unlink()
            except OSError:
                pass
        raise


def build_archives(root: Path = ROOT, releases_dir: Path = RELEASES_DIR) -> tuple[Path, Path]:
    out = _build_targets(("linux", "windows"), root, releases_dir)
    return out["linux"], out["windows"]


def build_linux_archive(root: Path = ROOT, releases_dir: Path = RELEASES_DIR) -> Path:
    return _build_targets(("linux",), root, releases_dir)["linux"]


def build_windows_archive(root: Path = ROOT, releases_dir: Path = RELEASES_DIR) -> Path:
    return _build_targets(("windows",), root, releases_dir)["windows"]


def _check_extracted_tree(label: str, rdir: Path, required, errors: list) -> None:
    for rel in required:
        if not (rdir / rel).is_file():
            errors.append(f"[{label} ARCHIVE] Missing required file: {rel}")
    if (rdir / "config" / "studio_settings.local.json").exists():
        errors.append(f"[{label} ARCHIVE] Must NOT bundle studio_settings.local.json!")
    if (rdir / "index" / "spawns_parsed").exists():
        errors.append(
            f"[{label} ARCHIVE] Must NOT bundle untracked "
            "index/spawns_parsed/ (derived game data)!")
    cfg_p = rdir / "config" / "studio_settings.json"
    if cfg_p.is_file():
        cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
        if cfg.get("anomaly_path") != "" or cfg.get("mo2_path") != "":
            errors.append(
                f"[{label} ARCHIVE] studio_settings.json contains "
                f"non-empty machine paths: {cfg}")
        if cfg.get("first_run_completed") is not False:
            errors.append(
                f"[{label} ARCHIVE] studio_settings.json must have "
                "first_run_completed=false!")
    target = label.lower() if label.lower() in PLATFORM_EXCLUDES else None
    for f in rdir.rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(rdir).as_posix()
        if _is_dev_only(rel, target):
            errors.append(
                f"[{label} ARCHIVE] Dev-only file in end-user "
                f"archive: {rel}")
            continue
        if f.suffix.lower() in GAME_ASSET_EXTS:
            errors.append(f"[{label} ARCHIVE] Bundled game asset: {rel}")
            continue
        if f.name in ("release_gate_check.py", "build_releases.py"):
            continue
        if f.suffix.lower() in {".so", ".dll", ".exe", ".pyd", ".png",
                                ".jpg", ".zip", ".cat"}:
            continue
        txt = f.read_text(encoding="utf-8", errors="ignore")
        for sub in FORBIDDEN_SUBSTRINGS:
            if sub in txt:
                errors.append(
                    f"[{label} ARCHIVE OPSEC] Forbidden string '{sub}' in {rel}")


def _linux_web_smoke(lin_root: Path, errors: list) -> None:
    """Start the extracted server on 127.0.0.1 and fetch the UI.

    This is the honest headless smoke test: the native GTK self-test
    needs a real display, so it only runs when DISPLAY/WAYLAND_DISPLAY
    is actually set (never faked with a guessed :0).
    """
    import socket
    import time as _time
    import urllib.request
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = os.environ.copy()
    env["ANOMALY_STUDIO_PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, str(lin_root / "backend" / "server.py"),
         "--port", str(port)],
        cwd=str(lin_root), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    try:
        deadline = _time.time() + 20
        body = None
        while _time.time() < deadline:
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/", timeout=3) as resp:
                    body = resp.read().decode("utf-8", errors="ignore")
                break
            except Exception:
                _time.sleep(0.3)
        if body is None or "ANOMALY" not in body.upper():
            out = ""
            if proc.poll() is not None and proc.stdout:
                out = proc.stdout.read()[-2000:]
                proc.stdout.close()
            errors.append(
                "[LINUX ARCHIVE SMOKE] extracted server did not serve "
                f"the UI on 127.0.0.1:{port}. {out}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        if proc.stdout is not None:
            proc.stdout.close()


def verify_linux_archive(linux_tar_path: Path | None = None,
                         smoke: bool = True) -> int:
    linux_tar_path = linux_tar_path or (RELEASES_DIR / LINUX_TAR_NAME)
    errors: list[str] = []
    if not linux_tar_path.is_file():
        print("RELEASE ARCHIVE CHECK FAILED: Missing Linux release "
              f"archive: {linux_tar_path}")
        return 1
    lin_sz = linux_tar_path.stat().st_size
    if lin_sz < 950_000:
        errors.append(
            f"Linux archive too small ({lin_sz:,} bytes < 950,000) — "
            "missing index or binary assets!")
    with tempfile.TemporaryDirectory(prefix="anomaly_studio_verify_") as tmp:
        lin_extract = Path(tmp) / "lin_ext"
        lin_extract.mkdir()
        _safe_extract_tar(linux_tar_path, lin_extract)
        lin_root = lin_extract / "AnomalyStudio"
        _check_extracted_tree("LINUX", lin_root, REQUIRED_LINUX, errors)
        if (lin_root / "AnomalyStudio").is_file() and not os.access(
                lin_root / "AnomalyStudio", os.X_OK):
            errors.append(
                "[LINUX ARCHIVE] ./AnomalyStudio binary is not "
                "executable (+x missing)")
        if not errors and smoke:
            _linux_web_smoke(lin_root, errors)
            if not errors and (os.environ.get("DISPLAY")
                               or os.environ.get("WAYLAND_DISPLAY")):
                proc = subprocess.run(
                    [str(lin_root / "AnomalyStudio"), "--self-test-ms=1400"],
                    cwd=str(lin_root), capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=20)
                if proc.returncode != 0:
                    errors.append(
                        "[LINUX ARCHIVE SELF-TEST] ./AnomalyStudio "
                        f"--self-test-ms=1400 exited {proc.returncode}: "
                        f"{proc.stderr[-2000:]}")
            elif not errors:
                print("[LINUX ARCHIVE] Native GTK self-test skipped: "
                      "no DISPLAY/WAYLAND_DISPLAY in this environment "
                      "(web smoke test ran instead).")
    if errors:
        print("RELEASE PACKAGE VERIFICATION FAILED:")
        for e in errors:
            print("  -", e)
        return 1
    print(f"[LINUX ARCHIVE PASS] {linux_tar_path.name} "
          f"({lin_sz / (1024 * 1024):.2f} MB) verified: launcher +x, "
          "clean default settings, no game assets, 0 OPSEC leaks"
          + (", extracted server smoke test passed." if smoke else "."))
    return 0


def _windows_web_smoke(win_root: Path, errors: list) -> None:
    """Start the extracted Windows server and fetch the UI."""
    import socket
    import time as _time
    import urllib.request
    py = win_root / "python" / "python.exe"
    if not py.is_file():
        errors.append("[WINDOWS ARCHIVE SMOKE] missing python/python.exe")
        return
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = os.environ.copy()
    env["ANOMALY_STUDIO_PORT"] = str(port)
    proc = subprocess.Popen(
        [str(py), str(win_root / "backend" / "server.py"), "--port", str(port)],
        cwd=str(win_root), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace")
    try:
        deadline = _time.time() + 25
        body = None
        while _time.time() < deadline:
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/", timeout=3) as resp:
                    body = resp.read().decode("utf-8", errors="ignore")
                break
            except Exception:
                _time.sleep(0.3)
        if body is None or "ANOMALY" not in body.upper():
            out = ""
            if proc.poll() is not None and proc.stdout:
                out = proc.stdout.read()[-2000:]
                proc.stdout.close()
            errors.append(
                "[WINDOWS ARCHIVE SMOKE] extracted server did not serve "
                f"the UI on 127.0.0.1:{port}. {out}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        if proc.stdout is not None:
            proc.stdout.close()


def _windows_binary_smoke(win_root: Path, errors: list) -> None:
    """Verify shipped PE binaries exist and the DLL export table is current."""
    exe = win_root / "AnomalyStudio.exe"
    dll = win_root / "backend" / "fast_cform.dll"
    if not exe.is_file() or exe.stat().st_size < 10_000:
        errors.append("[WINDOWS ARCHIVE SMOKE] AnomalyStudio.exe missing or too small")
    if not dll.is_file():
        errors.append("[WINDOWS ARCHIVE SMOKE] backend/fast_cform.dll missing")
        return
    spec_path = ROOT / "tools" / "build_fast_cform.py"
    if not spec_path.is_file():
        return
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_fast_cform", spec_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    try:
        report = mod.verify_library(dll)
    except (OSError, ValueError) as exc:
        errors.append(f"[WINDOWS ARCHIVE SMOKE] fast_cform.dll unreadable: {exc}")
        return
    if not report.get("ok"):
        errors.append(
            "[WINDOWS ARCHIVE SMOKE] fast_cform.dll export verify failed: "
            f"missing={report.get('missing')}")


def verify_windows_archive(win_zip_path: Path | None = None,
                           smoke: bool = True) -> int:
    win_zip_path = win_zip_path or (RELEASES_DIR / WINDOWS_ZIP_NAME)
    errors: list[str] = []
    if not win_zip_path.is_file():
        print("RELEASE ARCHIVE CHECK FAILED: Missing Windows release "
              f"archive: {win_zip_path}")
        return 1
    win_sz = win_zip_path.stat().st_size
    if win_sz < 15_000_000:
        errors.append(
            f"Windows archive too small ({win_sz:,} bytes < 15 MB) — "
            "embedded Python + Pillow runtime is missing!")
    with tempfile.TemporaryDirectory(prefix="anomaly_studio_verify_") as tmp:
        win_extract = Path(tmp) / "win_ext"
        win_extract.mkdir()
        _safe_extract_zip(win_zip_path, win_extract)
        win_root = win_extract / "AnomalyStudio"
        _check_extracted_tree("WINDOWS", win_root, REQUIRED_WINDOWS, errors)
        if not errors and smoke:
            _windows_binary_smoke(win_root, errors)
            if not errors:
                _windows_web_smoke(win_root, errors)
    if errors:
        print("RELEASE PACKAGE VERIFICATION FAILED:")
        for e in errors:
            print("  -", e)
        return 1
    print(f"[WINDOWS ARCHIVE PASS] {win_zip_path.name} "
          f"({win_sz / (1024 * 1024):.2f} MB) verified: embedded "
          "Python+Pillow, clean default settings, no game assets, "
          "0 OPSEC leaks"
          + (", extracted server smoke test passed." if smoke else "."))
    return 0


def verify_release_archives(linux_tar_path: Path | None = None,
                            win_zip_path: Path | None = None,
                            smoke: bool = True) -> int:
    rc_lin = verify_linux_archive(linux_tar_path, smoke=smoke)
    rc_win = verify_windows_archive(win_zip_path, smoke=smoke)
    if rc_lin == 0 and rc_win == 0:
        print("[RELEASE ARCHIVES PASS] Linux & Windows archives verified.")
    return 1 if (rc_lin or rc_win) else 0


def _check_targets(root: Path, args) -> tuple[str, ...]:
    """Platform selection for a dry-run/local check.

    Without an explicit platform, check Windows too only when its build
    prerequisites are actually present (this dev box has no Windows
    runtime/embedded Python).  Otherwise check Linux and print an explicit
    skip so the result is never mistaken for a full-platform pass.
    """
    if args.linux_only:
        return ("linux",)
    if args.windows_only:
        return ("windows",)
    win_exe = root / "AnomalyStudio.exe"
    win_py = root / "tools" / "win_runtime" / "python"
    if (win_exe.is_file() and not win_exe.is_symlink()
            and (win_py / "pythonw.exe").is_file()):
        return ("linux", "windows")
    print("[RELEASE CHECK] Windows prerequisites not found "
          "(AnomalyStudio.exe / embedded Python runtime); checking Linux only. "
          "Use --check --windows-only when the Windows runtime is available.")
    return ("linux",)


def run_check(targets: tuple[str, ...], root: Path = ROOT,
              smoke: bool = True) -> int:
    """Dry-run/local-check: build and verify in a temporary directory.

    Never writes to ``exports/releases`` and never touches git tags or
    releases.  Returns 0 only when every requested archive passes its
    packaging and smoke checks.
    """
    with tempfile.TemporaryDirectory(prefix="anomaly_studio_check_") as tmp:
        try:
            built = _build_targets(targets, root, Path(tmp))
        except RuntimeError as exc:
            print(f"[RELEASE CHECK FAILED] {exc}")
            return 1
        rc = 0
        if "linux" in targets:
            rc |= verify_linux_archive(built["linux"], smoke=smoke)
        if "windows" in targets:
            rc |= verify_windows_archive(built["windows"], smoke=smoke)
        if rc == 0:
            print("[RELEASE CHECK PASS] built and verified in a temporary "
                  "directory; no archive was written to exports/releases "
                  "and no tag/release was created.")
        return rc


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(
        description="Build/verify Anomaly Studio release archives. "
                    "Without flags both archives are built and verified "
                    "(needs the Windows launcher + embedded runtime). "
                    "--check/--dry-run builds and verifies in a temporary "
                    "directory and writes nothing.")
    parser.add_argument("--linux-only", action="store_true",
                        help="build+verify only the Linux archive")
    parser.add_argument("--windows-only", action="store_true",
                        help="build+verify only the Windows archive")
    parser.add_argument("--verify-only", action="store_true",
                        help="verify existing archives, build nothing")
    parser.add_argument("--check", "--dry-run", dest="check",
                        action="store_true",
                        help="dry-run/local-check: build+verify in a "
                             "temporary directory, write no release archive "
                             "(no exports/releases, no tags/releases)")
    parser.add_argument("--out-dir", default="",
                        help="output directory (default: exports/releases "
                             "inside the repo)")
    parser.add_argument("--no-smoke", action="store_true",
                        help="skip the extracted-server smoke test")
    args = parser.parse_args(argv)
    if args.linux_only and args.windows_only:
        parser.error("--linux-only and --windows-only are mutually exclusive")
    if args.check and args.verify_only:
        parser.error("--check/--dry-run and --verify-only are mutually exclusive")
    if args.check and args.out_dir:
        parser.error("--check/--dry-run writes to a temporary directory; "
                     "omit --out-dir")
    out_dir = Path(args.out_dir).expanduser() if args.out_dir else RELEASES_DIR
    smoke = not args.no_smoke
    if args.check:
        return run_check(_check_targets(ROOT, args), smoke=smoke)
    if args.verify_only:
        if args.linux_only:
            return verify_linux_archive(out_dir / LINUX_TAR_NAME, smoke=smoke)
        if args.windows_only:
            return verify_windows_archive(out_dir / WINDOWS_ZIP_NAME,
                                          smoke=smoke)
        return verify_release_archives(out_dir / LINUX_TAR_NAME,
                                       out_dir / WINDOWS_ZIP_NAME,
                                       smoke=smoke)
    if args.linux_only:
        path = build_linux_archive(releases_dir=out_dir)
        rc = verify_linux_archive(path, smoke=smoke)
        built = [path]
    elif args.windows_only:
        path = build_windows_archive(releases_dir=out_dir)
        rc = verify_windows_archive(path, smoke=smoke)
        built = [path]
    else:
        lin_p, win_p = build_archives(releases_dir=out_dir)
        rc = verify_release_archives(lin_p, win_p, smoke=smoke)
        built = [lin_p, win_p]
    if rc == 0:
        # Deliberately no Desktop/Downloads sync: recursively deleting
        # ~/Desktop/AnomalyStudio (a path the user may have repurposed)
        # is exactly the kind of foreign-path destruction a release
        # builder must never do. Copy manually if wanted.
        print("Release archive(s) ready:")
        for p in built:
            print(f"  {p}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
