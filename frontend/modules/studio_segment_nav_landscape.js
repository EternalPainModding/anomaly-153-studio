/**
 * Anomaly 1.5.3 Studio — Segment Nav Landscape Patcher
 *
 * Extracted from `frontend/studio_segment_nav.js` (whole-file M2.3 split).
 *
 * Owns `resolveCurrentMapCoordinates()`, `triggerPatch5Layers()` (POST
 * `/api/landscape/patch_5layers`) and `ensureLandscapeDrawerButton()` which
 * mounts the disabled 5-layer crater/hill patcher card in `#tab-map`.
 *
 * Imports `studioSegmentToast` (from `studio_segment_nav_toast.js`) as its
 * local `showStudioToast`, matching the IIFE-local binding the code had
 * before extraction. English (EN) only. Loads headless under Node (no DOM
 * access at import time).
 */

import { studioSegmentToast as showStudioToast } from "./studio_segment_nav_toast.js";

function resolveCurrentMapCoordinates() {
  let levelName = 'l01_escape';
  if (typeof window.currentLevel === 'string' && window.currentLevel) {
    levelName = window.currentLevel;
  } else {
    const badge = document.getElementById('currentLevelBadge') || document.getElementById('infoLevelName');
    if (badge && badge.textContent.trim()) {
      levelName = badge.textContent.trim();
    }
  }

  let targetPos = [0, 0, 0];
  let camPos = [0, 140, 220];

  const posXEl = document.getElementById('inspPosX');
  const posYEl = document.getElementById('inspPosY');
  const posZEl = document.getElementById('inspPosZ');

  if (window.mapControls && window.mapControls.target) {
    targetPos = [
      Number(window.mapControls.target.x.toFixed(3)),
      Number(window.mapControls.target.y.toFixed(3)),
      Number(window.mapControls.target.z.toFixed(3))
    ];
  } else if (posXEl && posYEl && posZEl && posXEl.value !== '') {
    targetPos = [
      parseFloat(posXEl.value) || 0,
      parseFloat(posYEl.value) || 0,
      parseFloat(posZEl.value) || 0
    ];
  }

  if (window.mapCamera && window.mapCamera.position) {
    camPos = [
      Number(window.mapCamera.position.x.toFixed(3)),
      Number(window.mapCamera.position.y.toFixed(3)),
      Number(window.mapCamera.position.z.toFixed(3))
    ];
  }

  return { level: levelName, targetPos, camPos };
}

export async function triggerPatch5Layers() {
  const { level, targetPos, camPos } = resolveCurrentMapCoordinates();
  const radiusInput = document.getElementById('landscapeRadius') || document.getElementById('sculptRadius');
  const heightInput = document.getElementById('landscapeStrength') || document.getElementById('sculptHeight');
  const modeInput = document.getElementById('landscapeMode') || document.getElementById('sculptMode');

  const radius = radiusInput ? parseFloat(radiusInput.value) || 12.0 : 12.0;
  const deltaY = heightInput ? parseFloat(heightInput.value) || -3.5 : -3.5;
  const mode = modeInput ? modeInput.value : (deltaY < 0 ? 'crater' : 'hill');

  try {
    const resp = await fetch('/api/landscape/patch_5layers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        level: level,
        position: targetPos,
        target_position: targetPos,
        camera_position: camPos,
        mode: mode,
        radius: radius,
        delta_y: deltaY,
        layers: ['level.geom', 'level.cform', 'level.details', 'level.ai', 'level.spawn']
      })
    });
    const data = await resp.json();
    if (!resp.ok || data.ok === false) {
      throw new Error(data.error || `HTTP ${resp.status}`);
    }
    showStudioToast(
      '5-Layer Map Patch Applied',
      `Level: ${level}\nTarget Position: [${targetPos.join(', ')}]\nPatched Layers: geom + cform + details + ai`,
      false
    );
    window.dispatchEvent(new CustomEvent('landscape5LayersPatched', { detail: data }));
  } catch (err) {
    showStudioToast('5-Layer Patch Error', String(err.message || err), true);
  }
}

function labsEnabled() {
  if (typeof document !== 'undefined' &&
      document.body &&
      document.body.classList.contains('rd-show-experimental-labs')) {
    return true;
  }
  if (typeof window !== 'undefined' &&
      typeof window.studioStorageGet === 'function') {
    return window.studioStorageGet('anomaly_studio_show_experimental_labs', '0') === '1';
  }
  return false;
}

export function ensureLandscapeDrawerButton() {
  if (!labsEnabled()) return;
  const mapWorkspace = document.getElementById('tab-map');
  if (!mapWorkspace) return;

  let drawer = document.getElementById('landscapeCraterCard');
  if (!drawer) {
    const inspectorBody = mapWorkspace.querySelector('.sidebar-right .inspector-body');
    if (inspectorBody) {
      drawer = document.createElement('div');
      drawer.id = 'landscapeCraterCard';
      drawer.className = 'stat-card studio-lab-stub';
      drawer.style.cssText = 'border-left:3px solid #c58a3a; background:#2c3133; margin-top:8px;';
      drawer.innerHTML = `
        <div style="font-weight:700;font-size:11px;color:#c58a3a;text-transform:uppercase;margin-bottom:6px;">
          5-Layer Landscape & Crater Patcher (not in this build)
        </div>
      `;
      inspectorBody.appendChild(drawer);
    }
  }

  if (drawer && !document.getElementById('btnPatch5Layers')) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'btnPatch5Layers';
    btn.className = 'btn btn-primary';
    btn.style.cssText = 'width:100%; margin-top:6px; padding:7px 10px; font-weight:700; text-align:center;';
    btn.textContent = 'Patch 5-Layer Crater/Hill — not in this build (backend 503)';
    btn.disabled = true;
    btn.title = 'Not in this build: level_5layer_patcher backend module is missing (HTTP 503)';
    btn.addEventListener('click', triggerPatch5Layers);
    drawer.appendChild(btn);
  }
}
