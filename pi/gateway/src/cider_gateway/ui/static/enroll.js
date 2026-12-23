"use strict";
document.getElementById("go").addEventListener("click", async () => {
  const code = document.getElementById("code").value.trim();
  try {
    setStatus("Checking code…");
    const begin = await post("/api/enroll/begin", { code });
    if (begin.status !== "ok") return setStatus("Could not start: " + (begin.reason || "error"));
    const o = begin.options;
    const cred = await navigator.credentials.create({ publicKey: {
      challenge: b64u.dec(o.challenge), rp: o.rp, user: { id: b64u.dec(o.user.id), name: o.user.name, displayName: o.user.displayName },
      pubKeyCredParams: o.pubKeyCredParams, authenticatorSelection: o.authenticatorSelection, attestation: "none", timeout: o.timeout } });
    const r = cred.response;
    const fin = await post("/api/enroll/finish", { code, credential: { id: cred.id, rawId: b64u.enc(cred.rawId), type: cred.type,
      response: { clientDataJSON: b64u.enc(r.clientDataJSON), attestationObject: b64u.enc(r.attestationObject) } } });
    if (fin.status !== "ok") return setStatus("Could not enrol: " + (fin.reason || "error"));
    localStorage.setItem("device-label", fin.label);
    setStatus("Enrolled as " + fin.label + ". Enabling notifications…");
    try { await enablePush(); setStatus("Enrolled as " + fin.label + ". Notifications are on."); }
    catch (err) { setStatus("Enrolled as " + fin.label + ". Notifications: " + err.message); }
  } catch (err) { setStatus("Cancelled or failed: " + (err && err.name === "NotAllowedError" ? "cancelled" : "error")); }
});
