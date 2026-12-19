/* Service worker de Fildeau (spec 004, D-210), servi à la racine (/sw.js) : il affiche chaque
   notification reçue et, au toucher, ouvre la page de la notification sur ce site seulement.
   Aucun gestionnaire « fetch » et aucun cache : les pages restent toujours celles du serveur
   (D-041). Le texte reçu ne contient que le type et le numéro (FR-006). */
"use strict";

var FALLBACK = "/notifications/";

self.addEventListener("install", function () {
  self.skipWaiting();
});

self.addEventListener("activate", function (event) {
  event.waitUntil(self.clients.claim());
});

function sameSite(url) {
  // Seulement un texte : new URL(undefined, …) donnerait « /undefined » sur ce site.
  if (typeof url !== "string" || !url) {
    return null;
  }
  try {
    var target = new URL(url, self.location.origin);
    return target.origin === self.location.origin ? target.href : null;
  } catch (error) {
    return null;
  }
}

self.addEventListener("push", function (event) {
  var data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (error) {
    data = {};
  }
  if (!data || typeof data !== "object") {
    data = {};  // « null », un nombre, un texte : rien de lisible, la notification s'affiche
  }
  var options = {
    body: typeof data.body === "string" ? data.body.slice(0, 120) : "Nouvelle notification",
    tag: typeof data.tag === "string" ? data.tag.slice(0, 64) : "fildeau",
    data: {url: sameSite(data.url) || sameSite(FALLBACK)}
  };
  if (typeof data.icon === "string" && sameSite(data.icon)) {
    options.icon = sameSite(data.icon);
  }
  event.waitUntil(self.registration.showNotification("Fildeau", options));
});

self.addEventListener("notificationclick", function (event) {
  event.notification.close();
  var url = (event.notification.data && sameSite(event.notification.data.url)) ||
    sameSite(FALLBACK);
  event.waitUntil(self.clients.openWindow(url));
});
