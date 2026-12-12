"use strict";

const MAX_TEXT = 8_000_000;

function asObject(value) {
  return value && typeof value === "object" ? value : { ok: false, message: "Invalid response" };
}

async function readJson(response) {
  const text = await response.text();
  if (text.length > MAX_TEXT) return { ok: false, message: "Response too large" };
  if (!text) return { ok: response.ok };
  try {
    const data = asObject(JSON.parse(text));
    if (!response.ok) data.ok = false;
    return data;
  } catch (err) {
    return { ok: false, message: "Response was not JSON" };
  }
}

export function getJson(url) {
  return fetch(url).then(readJson).catch(() => ({ ok: false, message: "Request failed" }));
}

export function postJson(url, body) {
  return fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {})
  }).then(readJson).catch(() => ({ ok: false, message: "Request failed" }));
}

export function getBuffer(url, signal) {
  return fetch(url, { signal: signal }).then((response) => {
    if (!response.ok) return null;
    return response.arrayBuffer();
  }).catch((err) => {
    if (err && err.name === "AbortError") throw err;
    return null;
  });
}
