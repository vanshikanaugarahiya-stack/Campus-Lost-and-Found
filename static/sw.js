/**
 * Service Worker for Campus Lost & Found System (PWA)
 * - Safely caches core static assets (CSS, JS, icons, offline page)
 * - Uses network-first for dynamic HTML pages so SQLite listings, stats,
 *   and AI Smart Matches always remain up to date
 * - Never intercepts POST requests or dynamic form submissions
 */

const CACHE_NAME = 'lost-and-found-static-v1';
const OFFLINE_URL = '/offline';

// Core static assets safe to pre-cache during installation
const PRECACHE_ASSETS = [
  '/static/css/style.css',
  '/static/js/main.js',
  '/static/images/placeholder.svg',
  '/static/images/icon-192.png',
  '/static/images/icon-512.png',
  '/static/images/icon-512-maskable.png',
  OFFLINE_URL
];

// Install event: pre-cache static assets
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(PRECACHE_ASSETS);
    }).then(() => self.skipWaiting())
  );
});

// Activate event: remove outdated caches and take control immediately
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((cacheNames) => {
      return Promise.all(
        cacheNames
          .filter((name) => name !== CACHE_NAME)
          .map((name) => caches.delete(name))
      );
    }).then(() => self.clients.claim())
  );
});

// Fetch event: safe caching strategy
self.addEventListener('fetch', (event) => {
  const { request } = event;

  // Never intercept non-GET requests (e.g. POST form submissions, admin actions)
  if (request.method !== 'GET') {
    return;
  }

  const url = new URL(request.url);

  // Ignore cross-origin requests (e.g., CDNs, Google Fonts) so browser handles them normally
  if (url.origin !== self.location.origin) {
    return;
  }

  // Strategy 1: Cache-first with background refresh for /static/ assets
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(
      caches.match(request).then((cachedResponse) => {
        const networkFetch = fetch(request)
          .then((networkResponse) => {
            if (networkResponse && networkResponse.status === 200) {
              const responseClone = networkResponse.clone();
              caches.open(CACHE_NAME).then((cache) => {
                cache.put(request, responseClone);
              });
            }
            return networkResponse;
          })
          .catch(() => cachedResponse);

        return cachedResponse || networkFetch;
      })
    );
    return;
  }

  // Strategy 2: Network-first for HTML page navigations, with offline fallback
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request).catch(() => {
        return caches.match(OFFLINE_URL);
      })
    );
    return;
  }
});
