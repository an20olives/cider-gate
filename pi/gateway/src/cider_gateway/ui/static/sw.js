// Notifications only. Nothing is cached: approval content must never be served from a cache.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) {}
  event.waitUntil(self.registration.showNotification(data.title || "Cider Press", {
    body: data.body || "Approve a send? Needs Tailscale",
    tag: data.id || "approval",
    data: { id: data.id || "" },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const id = event.notification.data && event.notification.data.id;
  const url = id ? "/a/" + encodeURIComponent(id) : "/";
  event.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(async (list) => {
    if (!list.length) return self.clients.openWindow(url);
    // An open app keeps showing its old page; tell it where to go, then bring it to the front.
    for (const c of list) { c.postMessage({ type: "open", url }); }
    const first = list[0];
    try { if (first.navigate) await first.navigate(url); } catch (e) {}
    return first.focus();
  }));
});
