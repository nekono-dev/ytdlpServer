// 通知だけを扱う。画面のファイルは保存しない (更新した画面が、すぐに使われるようにする)。
addEventListener("install", () => skipWaiting());
addEventListener("activate", (e) => e.waitUntil(clients.claim()));
addEventListener("push", (e) => {
  const { title, body } = e.data.json();
  e.waitUntil(registration.showNotification(title, { body, icon: "icons/icon-192.png" }));
});
// 通知を押すと、状況を開く
addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then(([page]) => {
    if (!page) return clients.openWindow("/?tab=jobs");
    page.postMessage({ open: "jobs" });
    return page.focus();
  }));
});
