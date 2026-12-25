/**
 * World / toolbar popovers: viewport-clamped fixed positioning so parent
 * overflow (toolbar max-height, viewport-container) never clips menus.
 */
"use strict";

const POPOVER_HOME = new WeakMap();

function ensurePopoverHost(doc) {
  let host = doc.getElementById("studioPopoverHost");
  if (!host) {
    host = doc.createElement("div");
    host.id = "studioPopoverHost";
    host.setAttribute("aria-hidden", "true");
    host.style.cssText =
      "position:fixed;inset:0;pointer-events:none;z-index:20000;overflow:visible;";
    doc.body.appendChild(host);
  }
  return host;
}

function findToggleButton(doc, menuId) {
  return doc.querySelector(`[onclick*="${menuId}"]`);
}

export function layoutStudioPopover(menu, anchor, doc) {
  const rect = anchor.getBoundingClientRect();
  const vw = doc.documentElement.clientWidth || window.innerWidth;
  const vh = doc.documentElement.clientHeight || window.innerHeight;
  menu.style.display = "grid";
  menu.style.visibility = "hidden";
  const mw = menu.offsetWidth || 320;
  const mh = menu.offsetHeight || 220;
  menu.style.visibility = "";
  let left = rect.left;
  let top = rect.bottom + 6;
  if (left + mw > vw - 8) left = Math.max(8, vw - mw - 8);
  if (top + mh > vh - 8) top = Math.max(8, rect.top - mh - 6);
  menu.style.left = `${Math.round(left)}px`;
  menu.style.top = `${Math.round(top)}px`;
}

function portalPopover(menu, anchor, doc) {
  if (!POPOVER_HOME.has(menu)) {
    POPOVER_HOME.set(menu, {
      parent: menu.parentElement,
      next: menu.nextSibling,
    });
  }
  const host = ensurePopoverHost(doc);
  host.appendChild(menu);
  menu.classList.add("studio-popover--open");
  menu.style.position = "fixed";
  menu.style.right = "auto";
  menu.style.bottom = "auto";
  menu.style.pointerEvents = "auto";
  layoutStudioPopover(menu, anchor, doc);
}

export function repositionOpenStudioPopovers(docIn) {
  const doc = docIn || (typeof document !== "undefined" ? document : null);
  if (!doc) return;
  doc.querySelectorAll(".studio-popover.studio-popover--open").forEach((menu) => {
    const anchor = findToggleButton(doc, menu.id) || menu.parentElement;
    if (anchor) layoutStudioPopover(menu, anchor, doc);
  });
}

function restorePopover(menu) {
  const home = POPOVER_HOME.get(menu);
  menu.classList.remove("studio-popover--open");
  menu.style.display = "none";
  menu.style.position = "";
  menu.style.left = "";
  menu.style.top = "";
  menu.style.pointerEvents = "";
  if (home && home.parent) {
    if (home.next && home.next.parentNode === home.parent) {
      home.parent.insertBefore(menu, home.next);
    } else {
      home.parent.appendChild(menu);
    }
  }
}

/** Hide every open toolbar popover and restore DOM placement. */
export function closeAllStudioPopovers(root) {
  const doc = root && root.querySelectorAll ? root : (typeof document !== "undefined" ? document : null);
  if (!doc) return;
  doc.querySelectorAll(".studio-popover.studio-popover--open").forEach((menu) => {
    restorePopover(menu);
  });
  doc.querySelectorAll(".studio-popover:not(.studio-popover--open)").forEach((menu) => {
    menu.style.display = "none";
  });
  doc.querySelectorAll('[aria-expanded="true"]').forEach((btn) => {
    if (btn.closest(".tgroup")) btn.setAttribute("aria-expanded", "false");
  });
}

/** Toggle one popover by element id (used by World toolbar). */
export function toggleStudioPopoverById(menuId, docIn) {
  const doc = docIn || (typeof document !== "undefined" ? document : null);
  if (!doc) return;
  const menu = doc.getElementById(menuId);
  if (!menu) return;
  const alreadyOpen = menu.classList.contains("studio-popover--open")
    || menu.style.display === "grid"
    || menu.style.display === "block";
  closeAllStudioPopovers(doc);
  const anchor =
    findToggleButton(doc, menuId)
    || menu.parentElement?.querySelector("button")
    || menu.parentElement;
  const btn = findToggleButton(doc, menuId);
  if (alreadyOpen) {
    if (btn) btn.setAttribute("aria-expanded", "false");
    return;
  }
  if (anchor) portalPopover(menu, anchor, doc);
  if (btn) btn.setAttribute("aria-expanded", "true");
}

if (typeof window !== "undefined") {
  window.closeAllStudioPopovers = () => closeAllStudioPopovers(document);
}