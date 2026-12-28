/**
 * Isolated Studio sandbox + private server lifecycle for capture runs.
 * Nothing is written to the repository's projects/, exports/, addons_input/
 * or .studio_cache/ directories.
 */
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';

import {
  getFreePort,
  waitForServer,
} from '../../../tests/lib/e2e_bootstrap.mjs';

function copyDir(src, dest) {
  if (!fs.existsSync(src)) {
    fs.mkdirSync(dest, { recursive: true });
    return;
  }
  fs.cpSync(src, dest, { recursive: true });
}

function readJson(filePath, fallback = {}) {
  try {
    return JSON.parse(fs.readFileSync(filePath, 'utf8'));
  } catch {
    return fallback;
  }
}

/**
 * Build a private ANOMALY_STUDIO_ROOT under <outDir>/.sandbox.
 * Read-only assets (frontend) are symlinked; writable trees are local copies
 * or fresh directories inside the sandbox.
 */
export function createSandbox({ repoDir, outDir }) {
  const sandboxRoot = path.join(outDir, '.sandbox');
  fs.rmSync(sandboxRoot, { recursive: true, force: true });
  fs.mkdirSync(sandboxRoot, { recursive: true });

  // Read-only frontend assets can be linked directly.
  fs.symlinkSync(path.join(repoDir, 'frontend'), path.join(sandboxRoot, 'frontend'), 'dir');

  // Writable/readable data trees stay inside the sandbox.
  copyDir(path.join(repoDir, 'config'), path.join(sandboxRoot, 'config'));
  copyDir(path.join(repoDir, 'index'), path.join(sandboxRoot, 'index'));
  copyDir(path.join(repoDir, 'projects'), path.join(sandboxRoot, 'projects'));
  fs.mkdirSync(path.join(sandboxRoot, 'exports'), { recursive: true });
  fs.mkdirSync(path.join(sandboxRoot, 'addons_input'), { recursive: true });
  fs.mkdirSync(path.join(sandboxRoot, '.studio_cache'), { recursive: true });
  fs.mkdirSync(path.join(sandboxRoot, '_tex_cache'), { recursive: true });

  // Small synthetic game fixture for deterministic startup without a live game install.
  const fixtureSrc = path.join(repoDir, 'tests', 'fixtures', 'e2e_anomaly');
  const fixtureDst = path.join(sandboxRoot, 'tests', 'fixtures', 'e2e_anomaly');
  if (fs.existsSync(fixtureSrc)) copyDir(fixtureSrc, fixtureDst);
  else fs.mkdirSync(fixtureDst, { recursive: true });

  const settingsTemplate = readJson(
    path.join(repoDir, 'config', 'studio_settings.json'),
    {},
  );
  const settings = {
    ...settingsTemplate,
    anomaly_path: fixtureDst,
    mo2_path: '',
    addons_input_path: path.join(sandboxRoot, 'addons_input'),
    mods_output_path: path.join(sandboxRoot, 'exports'),
    active_project: settingsTemplate.active_project || 'default',
    language: 'en',
    first_run_completed: true,
    setup_completed: true,
    autosave_enabled: false,
    e2e_hermetic: true,
  };
  const settingsPath = path.join(sandboxRoot, 'config', 'studio_settings.local.json');
  fs.writeFileSync(settingsPath, `${JSON.stringify(settings, null, 2)}\n`, 'utf8');

  return { sandboxRoot, settingsPath };
}

export async function startIsolatedServer({ repoDir, outDir }) {
  const { sandboxRoot, settingsPath } = createSandbox({ repoDir, outDir });
  const port = await getFreePort();
  const baseUrl = `http://127.0.0.1:${port}`;
  const env = {
    ...process.env,
    ANOMALY_STUDIO_ROOT: sandboxRoot,
    ANOMALY_STUDIO_E2E: '1',
    ANOMALY_STUDIO_E2E_SETTINGS: settingsPath,
    ANOMALY_STUDIO_LOG: process.env.ANOMALY_STUDIO_LOG || 'WARNING',
    PYTHONUNBUFFERED: '1',
  };
  delete env.ANOMALY_STUDIO_TOKEN;

  const logPath = path.join(sandboxRoot, 'server.log');
  const logFd = fs.openSync(logPath, 'a');
  const proc = spawn(
    'python3',
    [path.join(repoDir, 'backend', 'server.py'), '--port', String(port)],
    {
      cwd: sandboxRoot,
      env,
      stdio: ['ignore', logFd, logFd],
    },
  );
  fs.closeSync(logFd);

  let exited = false;
  proc.on('exit', () => { exited = true; });

  try {
    await waitForServer(`${baseUrl}/`, 30000);
  } catch (err) {
    if (!exited) proc.kill('SIGKILL');
    const logTail = fs.existsSync(logPath)
      ? fs.readFileSync(logPath, 'utf8').split('\n').slice(-20).join('\n')
      : '';
    throw new Error(`${err.message}\nServer log:\n${logTail}`);
  }

  return {
    proc,
    port,
    baseUrl,
    sandboxRoot,
    settingsPath,
    logPath,
    stop() {
      if (!proc.killed) proc.kill('SIGTERM');
      setTimeout(() => {
        if (!proc.killed) proc.kill('SIGKILL');
      }, 1500).unref();
    },
  };
}
