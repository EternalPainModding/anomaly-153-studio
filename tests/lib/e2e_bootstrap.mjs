/**
 * Shared Studio E2E bootstrap helpers (free port, backend server, Playwright paths).
 * Used by tests/screenshot_harness.mjs; does not modify tests/m51_responsive_matrix.mjs.
 */
import { spawn, spawnSync } from 'node:child_process';
import net from 'node:net';
import os from 'node:os';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createRequire } from 'node:module';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const DEFAULT_REPO_DIR = path.resolve(__dirname, '../..');

/** M5.1 responsive matrix (width, height, label). */
export const DEFAULT_M51_RESOLUTIONS = [
  [1280, 720, '720p'],
  [1920, 1080, '1080p'],
  [2560, 1440, '1440p'],
  [3840, 2160, '4K'],
  [2560, 1080, '21x9_2560'],
  [3440, 1440, '21x9_3440'],
  [5120, 1440, '32x9'],
];

export const CHROMIUM_LAUNCH_ARGS = [
  '--no-sandbox',
  '--disable-setuid-sandbox',
  '--enable-webgl',
  '--ignore-gpu-blocklist',
  '--use-gl=angle',
  '--use-angle=swiftshader',
];

export function getFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
    srv.on('error', reject);
  });
}

export async function waitForServer(url, timeoutMs = 20000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return true;
    } catch {
      /* retry */
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`Server at ${url} did not respond within ${timeoutMs}ms`);
}

/**
 * @returns {{ proc: import('node:child_process').ChildProcess, baseUrl: string, port: number }}
 */
export async function startStudioServer(repoDir = DEFAULT_REPO_DIR) {
  const port = await getFreePort();
  const e2eSettings = path.join(
    os.tmpdir(),
    `anomaly-studio-e2e-settings-${port}.json`,
  );
  const e2eEnv = {
    ...process.env,
    ANOMALY_STUDIO_E2E: '1',
    ANOMALY_STUDIO_E2E_SETTINGS: e2eSettings,
  };
  const setup = spawnSync('python3', ['tests/lib/e2e_fixture_setup.py'], {
    cwd: repoDir,
    encoding: 'utf-8',
    env: e2eEnv,
  });
  if (setup.status !== 0) {
    throw new Error(
      `e2e_fixture_setup failed: ${(setup.stderr || setup.stdout || '').trim()}`,
    );
  }
  const baseUrl = `http://127.0.0.1:${port}`;
  const proc = spawn('python3', ['backend/server.py', '--port', String(port)], {
    cwd: repoDir,
    stdio: ['ignore', 'pipe', 'pipe'],
    env: e2eEnv,
  });
  return { proc, baseUrl, port, e2eSettingsPath: e2eSettings };
}

export function stopServerProc(proc) {
  if (!proc || proc.killed) return;
  proc.kill('SIGTERM');
  setTimeout(() => {
    if (!proc.killed) proc.kill('SIGKILL');
  }, 1500).unref();
}

const PLAYWRIGHT_CANDIDATES = [
  () => process.env.PLAYWRIGHT_CORE_MODULE,
  () => path.join(os.homedir(), '.local/share/studio-browser-check/node_modules/playwright-core/index.js'),
  () => {
    const req = createRequire(import.meta.url);
    return req.resolve('playwright-core');
  },
];

function toImportSpecifier(modPath) {
  if (!modPath) return modPath;
  if (modPath.startsWith('file:')) return modPath;
  if (path.isAbsolute(modPath)) return pathToFileURL(modPath).href;
  return modPath;
}

export async function resolvePlaywrightModule() {
  for (const pick of PLAYWRIGHT_CANDIDATES) {
    try {
      const modPath = pick();
      if (!modPath) continue;
      if (modPath.endsWith('.js') && !fs.existsSync(modPath)) continue;
      const mod = await import(toImportSpecifier(modPath));
      if (mod.chromium || mod.default?.chromium) {
        return mod.default ?? mod;
      }
    } catch {
      /* try next */
    }
  }
  throw new Error(
    'playwright-core not found. Install it (e.g. npx playwright-core) or set PLAYWRIGHT_CORE_MODULE.',
  );
}

function listChromiumBins(rootDir) {
  if (!rootDir || !fs.existsSync(rootDir)) return [];
  const out = [];
  for (const ver of fs.readdirSync(rootDir)) {
    const linux = path.join(rootDir, ver, 'chrome-linux64', 'chrome');
    const linuxAlt = path.join(rootDir, ver, 'chrome-linux', 'chrome');
    for (const p of [linux, linuxAlt]) {
      if (fs.existsSync(p)) out.push(p);
    }
  }
  return out;
}

export function resolveChromiumExecutable() {
  if (process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH) {
    return process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH;
  }
  const caches = [
    process.env.PLAYWRIGHT_BROWSERS_PATH,
    path.join(os.homedir(), '.cache/ms-playwright'),
    path.join(process.env.HOME || '', '.cache/ms-playwright'),
  ].filter(Boolean);
  for (const cache of caches) {
    const bins = listChromiumBins(cache);
    if (bins.length) return bins.sort().at(-1);
  }
  return undefined;
}