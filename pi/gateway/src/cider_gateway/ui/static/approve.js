"use strict";
(function () {
  const card = document.getElementById("card");
  if (!card) return;
  const aid = card.dataset.aid, expires = Number(card.dataset.expires) * 1000, total = Number(card.dataset.total) * 1000;
  const pill = document.getElementById("pill"), bar = document.getElementById("bar");
  let busy = false;

  function show(status, note) {
    pill.textContent = status; pill.className = "pill " + status;
    setStatus(note || "");
    if (status !== "pending") { for (const id of ["slide", "deny"]) { const el = document.getElementById(id); if (el) el.remove(); } card.dataset.live = "0"; }
  }
  const NOTES = { sent: "Sent.", denied: "Denied. Nothing was sent.", expired: "This request expired. Nothing was sent.", failed: "Outcome unknown. Check before retrying." };
  function apply(out) {
    if (out.status === "pending") show("pending", out.message || "Not approved. Try again.");
    else show(out.status, NOTES[out.status] || "");
  }

  setInterval(() => {
    const left = Math.max(0, expires - Date.now());
    bar.style.transform = "scaleX(" + Math.min(1, left / total) + ")";
    if (left === 0 && card.dataset.live === "1") show("expired", NOTES.expired);
  }, 250);

  async function approve() {
    if (busy) return; busy = true;
    try {
      setStatus("Waiting for Face ID…");
      const info = await (await fetch("/api/request/" + encodeURIComponent(aid))).json();
      if (info.status && info.status !== "pending") return apply(info);
      const assertion = await sign(info);
      setStatus("Sending…");
      apply(await post("/api/decide/" + encodeURIComponent(aid), { assertion }));
    } catch (err) {
      setStatus("Not approved: " + (err && err.name === "NotAllowedError" ? "cancelled" : "something went wrong"));
      resetKnob();
    } finally { busy = false; }
  }

  const slide = document.getElementById("slide"), knob = document.getElementById("knob");
  function resetKnob() { if (knob) knob.style.transform = "translateX(0)"; }
  if (slide && knob) {
    let startX = null;
    const max = () => slide.clientWidth - knob.clientWidth - 8;
    knob.addEventListener("pointerdown", (ev) => { startX = ev.clientX; knob.setPointerCapture(ev.pointerId); });
    knob.addEventListener("pointermove", (ev) => { if (startX !== null) knob.style.transform = "translateX(" + Math.max(0, Math.min(max(), ev.clientX - startX)) + "px)"; });
    const end = (ev) => {
      if (startX === null) return;
      const x = ev.clientX - startX; startX = null;
      if (x >= max() * 0.9) approve(); else resetKnob();
    };
    knob.addEventListener("pointerup", end); knob.addEventListener("pointercancel", () => { startX = null; resetKnob(); });
  }
  const deny = document.getElementById("deny");
  if (deny) deny.addEventListener("click", async () => { apply(await post("/api/deny/" + encodeURIComponent(aid))); });
})();
