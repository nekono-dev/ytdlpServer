// 通知だけを扱う。画面のファイルは保存しない (更新した画面が、すぐに使われるようにする)。
addEventListener("install", () => skipWaiting());
addEventListener("activate", (e) => e.waitUntil(clients.claim()));
addEventListener("push", (e) => {
  const { title, body, url } = e.data.json();
  e.waitUntil(registration.showNotification(title, { body, icon: "icons/icon-192.png", data: { url: url || "/?tab=jobs" } }));
});
// 通知を押すと、状況か、そのサイトの設定を開く
addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = e.notification.data?.url || "/?tab=jobs";
  e.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then(([page]) => {
    if (!page) return clients.openWindow(url);
    page.postMessage({ open: url });
    return page.focus();
  }));
});
