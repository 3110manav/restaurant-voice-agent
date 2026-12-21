/* Sarthi's service worker: order alarms on the owner's phone when the dashboard isn't open (app/owner_push.py).
   It only shows the notification and opens the dashboard on a tap; it caches nothing. */

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { title: "Sarthi", body: event.data ? event.data.text() : "" };
  }
  event.waitUntil(
    self.registration.showNotification(data.title || "New order", {
      body: data.body || "",
      tag: data.tag, // the same order replaces its last notification...
      renotify: true, // ...and still rings and buzzes each time
      requireInteraction: true, // stays on screen until someone taps it (desktop Chrome, Android)
      vibrate: [300, 100, 300, 100, 300, 100, 300],
      icon: "/brand/sarthi-icon.png",
      badge: "/brand/sarthi-icon.png",
      data: { url: data.url || "/owner" },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL(event.notification.data?.url || "/owner", self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      const open = windows.find((w) => w.url.startsWith(self.location.origin + "/owner"));
      if (open) {
        open.navigate(url);
        return open.focus();
      }
      return self.clients.openWindow(url);
    })
  );
});
