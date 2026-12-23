"use strict";
const b64u = {
  enc(buf) { let s = ""; for (const b of new Uint8Array(buf)) s += String.fromCharCode(b); return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""); },
  dec(str) { str = str.replace(/-/g, "+").replace(/_/g, "/"); while (str.length % 4) str += "="; const bin = atob(str); const out = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i); return out.buffer; },
};
async function post(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body || {}) });
  let data = {}; try { data = await r.json(); } catch (e) {}
  return data;
}
function setStatus(text) { const el = document.getElementById("status"); if (el) el.textContent = text; }
// iCloud syncs passkeys between devices, so ask for this device's own one first: the log then names the
// right device. If that fails, the next try accepts any enrolled passkey.
let ownFirst = true;
function pickCredentials(info) {
  const own = (info.devices || {})[localStorage.getItem("device-label")];
  const ids = ownFirst && info.allowCredentials.includes(own) ? [own] : info.allowCredentials;
  ownFirst = false;
  return ids;
}
async function sign(info) {
  const cred = await navigator.credentials.get({ publicKey: {
    challenge: b64u.dec(info.challenge), rpId: info.rpId, userVerification: "required", timeout: 60000,
    allowCredentials: pickCredentials(info).map((id) => ({ type: "public-key", id: b64u.dec(id) })) } });
  const r = cred.response;
  return { id: cred.id, rawId: b64u.enc(cred.rawId), type: cred.type, response: {
    clientDataJSON: b64u.enc(r.clientDataJSON), authenticatorData: b64u.enc(r.authenticatorData),
    signature: b64u.enc(r.signature), userHandle: r.userHandle ? b64u.enc(r.userHandle) : null } };
}
async function enablePush() {
  // iOS only shows the permission prompt if it is requested first thing inside the tap handler.
  const permission = "Notification" in window ? await Notification.requestPermission() : "unsupported";
  if (permission !== "granted") {
    throw new Error("Permission is '" + permission + "'. " + (permission === "unsupported"
      ? "Open this from the Home Screen icon (iOS 16.4+)." : "Check Settings > Notifications > Approvals."));
  }
  // Safari and the Home Screen app keep separate storage, so ask once if this copy doesn't know its name.
  let label = localStorage.getItem("device-label");
  if (!label) { label = (prompt("Which enrolled device is this? (the name you enrolled, e.g. iphone)") || "").trim(); }
  if (!label) throw new Error("Enter the device name you enrolled.");
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) throw new Error("Add this page to your Home Screen first.");
  const reg = await navigator.serviceWorker.register("/sw.js");
  const { key } = await (await fetch("/api/vapid")).json();
  const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64u.dec(key) });
  const out = await post("/api/push/subscribe", { label, subscription: sub.toJSON() });
  if (out.status !== "ok") throw new Error("That name isn't an enrolled device.");
  localStorage.setItem("device-label", label);
  return out;
}

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.addEventListener("message", (ev) => {
    if (ev.data && ev.data.type === "open" && ev.data.url && location.pathname + location.search !== ev.data.url) location.href = ev.data.url;
  });
}
