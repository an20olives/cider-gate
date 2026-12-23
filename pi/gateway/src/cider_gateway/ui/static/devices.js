"use strict";
document.getElementById("notify").addEventListener("click", async () => {
  try { await enablePush(); setStatus("Notifications are on for this device."); } catch (err) { setStatus(err.message); }
});
document.getElementById("list").addEventListener("click", async (ev) => {
  const label = ev.target.dataset && ev.target.dataset.remove;
  if (!label || !confirm("Remove " + label + "? Another enrolled device must approve this.")) return;
  try {
    const info = await post("/api/devices/remove-request", { label });
    if (!info.request) return setStatus("Could not start removal.");
    setStatus("Waiting for Face ID…");
    const assertion = await sign(info);
    const out = await post("/api/devices/remove", { label, request: info.request, assertion });
    setStatus(out.status === "removed" ? label + " removed." : "Not removed: " + (out.reason || "error"));
    if (out.status === "removed") location.reload();
  } catch (err) { setStatus("Cancelled or failed."); }
});
