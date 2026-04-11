{\rtf1\ansi\ansicpg932\cocoartf2822
\cocoatextscaling0\cocoaplatform0{\fonttbl\f0\fswiss\fcharset0 Helvetica;}
{\colortbl;\red255\green255\blue255;}
{\*\expandedcolortbl;;}
\paperw11900\paperh16840\margl1440\margr1440\vieww11520\viewh8400\viewkind0
\pard\tx566\tx1133\tx1700\tx2267\tx2834\tx3401\tx3968\tx4535\tx5102\tx5669\tx6236\tx6803\pardirnatural\partightenfactor0

\f0\fs24 \cf0 const CACHE = "habit-v1";\
const FILES = ["/", "/index.html", "/manifest.json"];\
\
self.addEventListener("install", e => \{\
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)));\
  self.skipWaiting();\
\});\
\
self.addEventListener("activate", e => \{\
  e.waitUntil(caches.keys().then(keys =>\
    Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))\
  ));\
  self.clients.claim();\
\});\
\
self.addEventListener("fetch", e => \{\
  e.respondWith(\
    caches.match(e.request).then(cached => cached || fetch(e.request))\
  );\
\});}