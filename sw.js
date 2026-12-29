const CACHE_NAME = "moamoa-shell-v220";
const OFFLINE_URL = "./offline.html";
const APP_SHELL = [
  "./","./index.html","./gacha.html","./collection.html","./character.html",
  "./shop.html","./orders.html","./payment-success.html","./payment-fail.html","./payment-result.js","./gacha-ticket-payment-result.html","./gacha-ticket-payment-fail.html","./gacha-ticket-payment-result.js","./gacha-ticket.js","./gacha-ticket-history.js","./event.html","./mypage.html","./auth.html","./terms.html","./privacy.html","./offline.html",
  "./manifest.webmanifest","./styles.css","./home.css","./app.js","./cloud-sync.js","./promotions.js","./site-design.js",
  "./auth-page.js","./mypage.js","./orders.js","./announcements.js","./home-ranking.js","./supabase-config.js","./pwa.js",
  "./assets/moamoa-app-icon.svg","./assets/nav-home.svg","./assets/nav-gacha.svg",
  "./assets/nav-book.svg","./assets/nav-shop.svg","./assets/nav-event.svg",
  "./assets/nav-search.svg","./assets/icon-star.svg","./assets/icon-crown.svg",
  "./assets/icon-heart.svg","./assets/gift-box.svg","./assets/hero-characters.svg",
  "./assets/hero-world.jpg","./assets/moamoa-hero-scene.svg","./assets/event-art.jpg","./assets/tori.svg",
  "./assets/mongi.svg","./assets/paenggu.svg","./assets/nabi.svg","./assets/mochi.svg",
  "./assets/ppiyak.svg","./assets/goods-case.svg","./assets/goods-keyring.svg",
  "./assets/goods-grip.svg","./assets/goods-sticker.svg"
];

self.addEventListener("install", event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => cache.addAll(APP_SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(key => key.startsWith("moamoa-") && key !== CACHE_NAME).map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then(response => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then(cache => cache.put(request, copy));
          }
          return response;
        })
        .catch(async () => (await caches.match(request)) || (await caches.match(OFFLINE_URL))
      )
    );
    return;
  }

  if (["style", "script", "image", "font"].includes(request.destination)) {
    event.respondWith(
      fetch(request)
        .then(response => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then(cache => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => caches.match(request, { ignoreSearch: true }))
    );
  }
});
