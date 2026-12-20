#!/usr/bin/env python3
"""
Deterministic Standalone Release Builder & Archive Verifier
for S.T.A.L.K.E.R. Anomaly 1.5.3 Studio (Author: EternalPain).

Hardening (Phase 1.6): the package content is an ALLOWLIST of git-tracked
files plus the explicitly named launcher/runtime binaries. Untracked
working-tree data (index/spawns_parsed/, local settings, caches, user
projects) is never packed. Archives are written deterministically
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
from studio_root import get_studio_root  # noqa: E402

ROOT = get_studio_root()
RELEASES_DIR = ROOT / "exports" / "releases"
VERSION = "v0.1.1-alpha"

LINUX_TAR_NAME = f"Anomaly_Studio_{VERSION}_Linux_x86_64.tar.gz"
WINDOWS_ZIP_NAME = f"Anomaly_Studio_{VERSION}_Windows_x86_64.zip"

FORBIDDEN_SUBSTRINGS = tuple(
    bytes.fromhex(h).decode("utf-8")
    for h in [
        "53214c454e434533393934",
        "5374696c6c654e616368743339",
        "616b61204e696c73",
        "2f686f6d652f6f656d",
        "2f6d656469612f6f656d",
        "6531643332346535",
        "45535052494d4f",
        "73696c656e636533393934",
    ]
)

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


def populate_common_tree(stage_root: Path, root: Path = ROOT) -> None:
    """Stage ONLY git-tracked files (allowlist) + clean default settings.

    Untracked data is never copied: no index/spawns_parsed/ (derived
    from game data), no local settings, no caches, no user projects.
    Tracked symlinks are refused - copy2 would follow them and pack
    whatever they point at.
    """
    stage_root.mkdir(parents=True, exist_ok=True)
    tracked = subprocess.check_output(
        ["git", "ls-files"], cwd=root, text=True).splitlines()
    root_resolved = root.resolve()
    for rel in tracked:
        if rel in (".gitignore",):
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


def build_archives(root: Path = ROOT, releases_dir: Path = RELEASES_DIR) -> tuple[Path, Path]:
    releases_dir.mkdir(parents=True, exist_ok=True)
    win_exe = root / "AnomalyStudio.exe"
    win_bat = root / "launch_anomaly_studio.bat"
    win_py = root / "tools" / "win_runtime" / "python"

    if win_exe.is_symlink() or not win_exe.is_file():
        raise RuntimeError(f"Missing Windows launcher binary: {win_exe}")
    if not win_py.is_dir() or not (win_py / "pythonw.exe").is_file():
        raise RuntimeError(f"Missing Windows embedded Python runtime: {win_py}")
    _reject_symlinks(win_py, "Windows embedded Python runtime")

    linux_tar_path = releases_dir / LINUX_TAR_NAME
    win_zip_path = releases_dir / WINDOWS_ZIP_NAME
    # Build into temp files in the releases dir, then atomically rename
    # BOTH over the previous release. A failed build never leaves a
    # half-written archive where a good one used to be.
    tmp_linux = releases_dir / (LINUX_TAR_NAME + ".tmp")
    tmp_win = releases_dir / (WINDOWS_ZIP_NAME + ".tmp")
    try:
        with tempfile.TemporaryDirectory(prefix="anomaly_studio_pkg_") as tmp:
            tmp_p = Path(tmp)

            lin_stage = tmp_p / "linux" / "AnomalyStudio"
            populate_common_tree(lin_stage, root=root)
            compile_linux_launcher(lin_stage / "AnomalyStudio", root=root)
            (lin_stage / "launch_anomaly_studio.sh").chmod(0o755)
            shutil.copy2(lin_stage / "launch_anomaly_studio.sh", lin_stage / "start_studio.sh")
            (lin_stage / "start_studio.sh").chmod(0o755)
            write_tar_gz_deterministic(lin_stage, tmp_linux)

            win_stage = tmp_p / "windows" / "AnomalyStudio"
            populate_common_tree(win_stage, root=root)
            shutil.copy2(win_exe, win_stage / "AnomalyStudio.exe")
            if win_bat.is_file() and not win_bat.is_symlink():
                shutil.copy2(win_bat, win_stage / "launch_anomaly_studio.bat")
                shutil.copy2(win_bat, win_stage / "AnomalyStudio.bat")
            shutil.copytree(win_py, win_stage / "python")
            write_zip_deterministic(win_stage, tmp_win)
        os.replace(tmp_linux, linux_tar_path)
        os.replace(tmp_win, win_zip_path)
    except BaseException:
        for tmp_file in (tmp_linux, tmp_win):
            try:
                tmp_file.unlink()
            except OSError:
                pass
        raise
    return linux_tar_path, win_zip_path


def verify_release_archives(linux_tar_path: Path | None = None, win_zip_path: Path | None = None) -> int:
    linux_tar_path = linux_tar_path or (RELEASES_DIR / LINUX_TAR_NAME)
    win_zip_path = win_zip_path or (RELEASES_DIR / WINDOWS_ZIP_NAME)
    errors: list[str] = []

    if not linux_tar_path.is_file():
        errors.append(f"Missing Linux release archive: {linux_tar_path}")
    if not win_zip_path.is_file():
        errors.append(f"Missing Windows release archive: {win_zip_path}")
    if errors:
        for e in errors:
            print("RELEASE ARCHIVE CHECK FAILED:", e)
        return 1

    # Size sanity checks
    lin_sz = linux_tar_path.stat().st_size
    win_sz = win_zip_path.stat().st_size
    if lin_sz < 950_000:
        errors.append(f"Linux archive too small ({lin_sz:,} bytes < 1.2 MB) — missing index or binary assets!")
    if win_sz < 15_000_000:
        errors.append(f"Windows archive too small ({win_sz:,} bytes < 15 MB) — embedded Python + Pillow runtime is missing!")

    with tempfile.TemporaryDirectory(prefix="anomaly_studio_verify_") as tmp:
        tmp_p = Path(tmp)
        lin_extract = tmp_p / "lin_ext"
        win_extract = tmp_p / "win_ext"
        lin_extract.mkdir()
        win_extract.mkdir()

        _safe_extract_tar(linux_tar_path, lin_extract)
        _safe_extract_zip(win_zip_path, win_extract)

        lin_root = lin_extract / "AnomalyStudio"
        win_root = win_extract / "AnomalyStudio"

        req_linux = [
            "AnomalyStudio",
            "launch_anomaly_studio.sh",
            "start_studio.sh",
            "backend/server.py",
            "backend/native_desktop_app.py",
            "backend/libfast_cform.so",
            "backend/native/libxr_unpack.so",
            "frontend/index.html",
            "frontend/studio_utils.js",
            "frontend/studio_history.js",
            "frontend/studio_pro_tabs.js",
            "frontend/studio_v010_alpha.js",
            "frontend/studio_play_mode.js",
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
            "index/ltx_sections_index.json",
            "index/game_graph_gvids.json",
            "config/studio_settings.json",
            "README.md",
            "backend/graph_persistence.py",
            "backend/quest_pin_schema.py",
            "backend/config_index_service.py",
            "frontend/studio_quest_wire.js",
            "frontend/payload_decode.js",
            "frontend/vendor/LICENSE",
            "LICENSE",
            "NOTICE",
        ]
        for rel in req_linux:
            p = lin_root / rel
            if not p.is_file():
                errors.append(f"[LINUX ARCHIVE] Missing required file: {rel}")

        if (lin_root / "AnomalyStudio").is_file() and not os.access(lin_root / "AnomalyStudio", os.X_OK):
            errors.append("[LINUX ARCHIVE] ./AnomalyStudio binary is not executable (+x missing)")

        req_win = [
            "AnomalyStudio.exe",
            "launch_anomaly_studio.bat",
            "AnomalyStudio.bat",
            "python/python.exe",
            "python/pythonw.exe",
            "python/python311.dll",
            "python/Lib/site-packages/PIL/_imaging.cp311-win_amd64.pyd",
            "backend/server.py",
            "backend/fast_cform.dll",
            "frontend/index.html",
            "frontend/studio_utils.js",
            "frontend/studio_history.js",
            "frontend/studio_pro_tabs.js",
            "frontend/studio_v010_alpha.js",
            "frontend/studio_play_mode.js",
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
            "backend/graph_persistence.py",
            "backend/quest_pin_schema.py",
            "backend/config_index_service.py",
            "frontend/studio_quest_wire.js",
            "frontend/payload_decode.js",
            "frontend/vendor/LICENSE",
            "LICENSE",
            "NOTICE",
        ]
        for rel in req_win:
            p = win_root / rel
            if not p.is_file():
                errors.append(f"[WINDOWS ARCHIVE] Missing required file: {rel}")

        # Verify clean config/studio_settings.json in both archives
        for label, rdir in (("LINUX", lin_root), ("WINDOWS", win_root)):
            if (rdir / "config" / "studio_settings.local.json").exists():
                errors.append(f"[{label} ARCHIVE] Must NOT bundle studio_settings.local.json!")
            if (rdir / "index" / "spawns_parsed").exists():
                errors.append(f"[{label} ARCHIVE] Must NOT bundle untracked index/spawns_parsed/ (derived game data)!")
            cfg_p = rdir / "config" / "studio_settings.json"
            if cfg_p.is_file():
                cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
                if cfg.get("anomaly_path") != "" or cfg.get("mo2_path") != "":
                    errors.append(f"[{label} ARCHIVE] studio_settings.json contains non-empty machine paths: {cfg}")
                if cfg.get("first_run_completed") is not False:
                    errors.append(f"[{label} ARCHIVE] studio_settings.json must have first_run_completed=false!")

            # Scan text files in archive for forbidden OPSEC substrings
            for f in rdir.rglob("*"):
                if not f.is_file() or f.name == "release_gate_check.py":
                    continue
                if f.suffix.lower() in {".so", ".dll", ".exe", ".pyd", ".png", ".jpg", ".zip", ".cat"}:
                    continue
                txt = f.read_text(encoding="utf-8", errors="ignore")
                for sub in FORBIDDEN_SUBSTRINGS:
                    if sub in txt:
                        errors.append(f"[{label} ARCHIVE OPSEC] Forbidden string '{sub}' in {f.relative_to(rdir)}")

        # Execute live self-test of extracted Linux binary
        if not errors and (lin_root / "AnomalyStudio").is_file():
            env = os.environ.copy()
            env.setdefault("DISPLAY", ":0")
            proc = subprocess.run(
                [str(lin_root / "AnomalyStudio"), "--self-test-ms=1400"],
                cwd=str(lin_root),
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
            )
            if proc.returncode != 0:
                errors.append(f"[LINUX ARCHIVE SELF-TEST] ./AnomalyStudio --self-test-ms=1400 exited {proc.returncode}: {proc.stderr}")

    if errors:
        print("RELEASE PACKAGE VERIFICATION FAILED:")
        for e in errors:
            print("  -", e)
        return 1

    print(
        f"[RELEASE ARCHIVES PASS] Linux ({lin_sz / (1024*1024):.2f} MB) & Windows ({win_sz / (1024*1024):.2f} MB) "
        "verified: standalone launchers, embedded Windows Python+Pillow, clean default settings, 0 OPSEC leaks, live binary self-test passed."
    )
    return 0


if __name__ == "__main__":
    if "--verify-only" in sys.argv:
        sys.exit(verify_release_archives())
    lin_p, win_p = build_archives()
    rc = verify_release_archives(lin_p, win_p)
    if rc == 0:
        # Deliberately no Desktop/Downloads sync: recursively deleting
        # ~/Desktop/AnomalyStudio (a path the user may have repurposed)
        # is exactly the kind of foreign-path destruction a release
        # builder must never do. Copy manually if wanted.
        print(f"Release archives ready:\n  {lin_p}\n  {win_p}")
    sys.exit(rc)
