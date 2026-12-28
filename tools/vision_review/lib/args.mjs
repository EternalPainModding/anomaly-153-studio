/**
 * CLI argument parsing for the deterministic visual-review capture harness.
 */

export const DEFAULT_VIEWPORT = { width: 1600, height: 900 };
export const QUICK_VIEWPORT = { width: 1280, height: 720 };
export const MAX_SCREENSHOT_WIDTH = 3840;

export function parseViewport(raw) {
  const match = /^(\d+)x(\d+)$/i.exec(String(raw || '').trim());
  if (!match) {
    throw new Error(`Invalid viewport "${raw}" (expected WIDTHxHEIGHT, e.g. 1280x720)`);
  }
  const width = Number(match[1]);
  const height = Number(match[2]);
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 320 || height < 240) {
    throw new Error(`Viewport "${raw}" is too small (minimum 320x240)`);
  }
  if (width > MAX_SCREENSHOT_WIDTH) {
    throw new Error(
      `Viewport width ${width} exceeds the ${MAX_SCREENSHOT_WIDTH}px screenshot limit`,
    );
  }
  return { width, height };
}

export function parseArgs(argv) {
  const opts = {
    outDir: null,
    quick: false,
    tabs: 'all',
    viewport: null,
    baseUrl: null,
    fullReview: false,
    extraStates: false,
    secondViewport: null,
    help: false,
  };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    const takeValue = (name) => {
      const value = argv[++i];
      if (value === undefined || value.startsWith('--')) {
        throw new Error(`Missing value for ${name}`);
      }
      return value;
    };
    if (arg === '--out') opts.outDir = takeValue('--out');
    else if (arg === '--quick') opts.quick = true;
    else if (arg === '--tabs') opts.tabs = takeValue('--tabs');
    else if (arg === '--viewport') opts.viewport = takeValue('--viewport');
    else if (arg === '--second-viewport') opts.secondViewport = takeValue('--second-viewport');
    else if (arg === '--full-review') opts.fullReview = true;
    else if (arg === '--extra-states') opts.extraStates = true;
    else if (arg === '--base-url') opts.baseUrl = takeValue('--base-url');
    else if (arg === '--help' || arg === '-h') opts.help = true;
    else throw new Error(`Unknown argument: ${arg}`);
  }

  if (opts.help) return opts;
  if (!opts.outDir) throw new Error('--out <dir> is required');

  if (opts.tabs !== 'all') {
    if (!/^\d+$/.test(opts.tabs) || Number(opts.tabs) < 1) {
      throw new Error(`Invalid --tabs value "${opts.tabs}" (expected "all" or a positive number)`);
    }
    opts.tabLimit = Number(opts.tabs);
  }
  if (opts.quick) opts.tabLimit = 2;

  if (opts.viewport) {
    opts.viewport = parseViewport(opts.viewport);
  } else {
    opts.viewport = opts.quick ? { ...QUICK_VIEWPORT } : { ...DEFAULT_VIEWPORT };
  }

  if (opts.fullReview) {
    opts.extraStates = true;
    if (!opts.secondViewport) opts.secondViewport = { width: 2560, height: 1440 };
  }
  if (opts.secondViewport) {
    opts.secondViewport = typeof opts.secondViewport === 'string'
      ? parseViewport(opts.secondViewport)
      : opts.secondViewport;
    if (opts.quick) {
      throw new Error('--quick cannot be combined with --second-viewport/--full-review');
    }
  }

  if (opts.baseUrl) {
    let url;
    try {
      url = new URL(opts.baseUrl);
    } catch {
      throw new Error(`Invalid --base-url "${opts.baseUrl}"`);
    }
    const port = url.port || (url.protocol === 'https:' ? '443' : '80');
    if (port === '18080') {
      throw new Error('Refusing to capture the live studio server on port 18080');
    }
    opts.baseUrl = url.origin;
  }
  return opts;
}

export function helpText() {
  return `Anomaly Studio deterministic capture harness

Usage:
  node tools/vision_review/capture.mjs --out <dir> [options]

Options:
  --out <dir>          Output directory (required)
  --quick              Capture the first 2 tabs at 1280x720
  --tabs all|<n>       Capture all top-level tabs or only the first <n>
  --viewport <WxH>     Viewport size (default ${DEFAULT_VIEWPORT.width}x${DEFAULT_VIEWPORT.height}, max width ${MAX_SCREENSHOT_WIDTH})
  --second-viewport <WxH>  Also capture layout-heavy tabs at a second size (e.g. 2560x1440)
  --full-review        Capture all tabs at the main viewport, layout-heavy tabs at 2560x1440, and extra UI states
  --extra-states       Also capture extra UI states (level loaded, project loaded, empty search, backend error)
  --base-url <url>     Use an already-running server (port 18080 is refused)
  --help               Show this help

Without --base-url the harness starts its own server on a free port with an
isolated ANOMALY_STUDIO_ROOT and settings file inside <dir>/.sandbox.`;
}
