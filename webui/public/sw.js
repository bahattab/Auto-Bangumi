// ponytail: self-destroying SW that removes old SWs registered before 2023-09; delete this file in 4.1
// SWs registered by the old vite-plugin-pwa still check /sw.js for updates. After fetching this file:
// clear the caches it left, unregister itself, then reload the pages it controls, back to plain requests without a SW
self.addEventListener('install', () => self.skipWaiting());

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(keys.map((key) => caches.delete(key)));
      await self.registration.unregister();
      const clients = await self.clients.matchAll({ type: 'window' });
      clients.forEach((client) => client.navigate(client.url));
    })()
  );
});
