/* Activation des notifications de l'appareil (spec 004, US6, FR-004, FR-005). Chargé par
   base.html (un script du gabarit ne s'exécuterait pas après un échange de HTMX) et démarré pour
   la zone #ntf-activate sur htmx:load. Montre l'explication qui convient (navigateur incapable,
   iPhone sans ajout à l'écran d'accueil, autorisation refusée), sinon le bouton : autorisation
   du navigateur, service worker, abonnement avec la clé publique du serveur, puis envoi de
   l'abonnement (adresse et clés de chiffrement du navigateur) au serveur, qui envoie une
   notification d'essai. Aucun HTML injecté, aucun style en ligne. Montre aussi, à l'accueil, que
   l'appareil qu'on tient ne reçoit pas les alertes (#ntf-reminder, D-644). */
(function () {
  "use strict";

  function decode(text) {
    var padded = (text + "===".slice((text.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/");
    var raw = window.atob(padded);
    var bytes = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i += 1) {
      bytes[i] = raw.charCodeAt(i);
    }
    return bytes;
  }

  function encode(buffer) {
    var bytes = new Uint8Array(buffer);
    var text = "";
    for (var i = 0; i < bytes.length; i += 1) {
      text += String.fromCharCode(bytes[i]);
    }
    return window.btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function isIphone() {
    var apple = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
      (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    var installed = navigator.standalone === true ||
      (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches);
    return apple && !installed;
  }

  function supported() {
    return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  }

  function showState(zone, name, message) {
    zone.querySelectorAll("[data-state]").forEach(function (element) {
      element.hidden = element.getAttribute("data-state") !== name;
    });
    if (name === "error") {
      var box = zone.querySelector('[data-state="error"]');
      box.textContent = message || "L'activation n'a pas abouti. Réessayez dans un moment.";
    }
  }

  // Seuls les messages écrits pour la personne (ceux de Fildeau) s'affichent tels quels ; une
  // erreur du navigateur ou une page d'erreur reçue à la place du JSON est un texte technique,
  // souvent en anglais : le message général la remplace.
  function failure(message) {
    var error = new Error(message);
    error.forPerson = true;
    return error;
  }

  function send(zone, subscription) {
    var data = subscription.toJSON ? subscription.toJSON() : {};
    var keys = data.keys || {};
    var form = new FormData();
    form.append("endpoint", subscription.endpoint);
    form.append("p256dh", keys.p256dh || encode(subscription.getKey("p256dh")));
    form.append("auth", keys.auth || encode(subscription.getKey("auth")));
    form.append("csrfmiddlewaretoken", zone.querySelector("input[name=csrfmiddlewaretoken]").value);
    return window.fetch(zone.getAttribute("data-subscribe"), {
      method: "POST",
      body: form,
      credentials: "same-origin",
      redirect: "manual"
    }).then(function (response) {
      if (response.type === "opaqueredirect") {
        throw failure("Votre session est finie\u00a0: reconnectez-vous, puis réessayez.");
      }
      return response.json().then(function (answer) {
        if (!response.ok || !answer.ok) {
          throw failure(answer.message || "");
        }
      });
    });
  }

  function activate(zone) {
    showState(zone, "busy");
    window.Notification.requestPermission().then(function (permission) {
      if (permission !== "granted") {
        showState(zone, permission === "denied" ? "denied" : "ready");
        return null;
      }
      return navigator.serviceWorker.register(zone.getAttribute("data-worker"), {scope: "/"})
        .then(function () {
          return navigator.serviceWorker.ready;
        })
        .then(function (registration) {
          return registration.pushManager.getSubscription().then(function (existing) {
            var key = zone.getAttribute("data-key");
            var used = existing && existing.options && existing.options.applicationServerKey;
            if (existing && (!used || encode(used) === key)) {
              return existing;
            }
            // Abonné avec une ancienne clé du serveur : rien n'arriverait plus (D-903).
            return Promise.resolve(existing && existing.unsubscribe()).then(function () {
              return registration.pushManager.subscribe({
                userVisibleOnly: true,
                applicationServerKey: decode(key)
              });
            });
          });
        })
        .then(function (subscription) {
          return send(zone, subscription);
        })
        .then(function () {
          window.location.reload();
        });
    }).catch(function (error) {
      showState(zone, "error", error && error.forPerson ? error.message : "");
    });
  }

  // Empreinte SHA-256 (hexadécimale) d'une adresse d'envoi, comme celles que donne la page.
  function digest(text) {
    return window.crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)).then(function (buffer) {
      return Array.prototype.map.call(new Uint8Array(buffer), function (byte) {
        return ("0" + byte.toString(16)).slice(-2);
      }).join("");
    });
  }

  // Empreinte de l'appareil qu'on tient s'il est déjà inscrit (sa souscription est parmi les
  // empreintes ``data-endpoints`` de la personne), sinon "".
  function held(element) {
    var known = (element.getAttribute("data-endpoints") || "").split(" ").filter(Boolean);
    if (!known.length || !supported() || window.Notification.permission !== "granted" || !(window.crypto && window.crypto.subtle)) {
      return Promise.resolve("");
    }
    return navigator.serviceWorker.getRegistration("/").then(function (registration) {
      return registration ? registration.pushManager.getSubscription() : null;
    }).then(function (subscription) {
      return subscription ? digest(subscription.endpoint) : "";
    }).then(function (hash) {
      return known.indexOf(hash) !== -1 ? hash : "";
    }).catch(function () {
      return "";
    });
  }

  // L'appareil qu'on tient, déjà inscrit : la page le dit à la place du bouton (constat R58-1)
  // et le nomme « Cet appareil » dans la liste (constat R58-4). Sinon, rien ne change.
  function showActive(zone) {
    held(zone).then(function (hash) {
      if (!hash) {
        return;
      }
      showState(zone, "active");
      document.querySelectorAll("[data-endpoint]").forEach(function (item) {
        var mark = item.querySelector("[data-this]");
        if (mark) {
          mark.hidden = item.getAttribute("data-endpoint") !== hash;
        }
      });
    });
  }

  // Sur l'appareil qui reçoit déjà, la cloche ne propose plus de l'activer (constat R58-4).
  function hideHint(hint) {
    held(hint).then(function (hash) {
      if (hash) {
        hint.hidden = true;
      }
    });
  }

  // Rappel de l'accueil (constat R48-5, D-644) : montré quand l'appareil qu'on tient ne reçoit pas
  // les alertes (jamais activées, refusées, ou retiré par la Direction) ; jamais sur un ordinateur.
  // « Fermer » le cache sur cet appareil, tant que les alertes n'y ont pas été activées.
  var CLOSED = "fildeau-rappel-alertes-ferme";

  function closed(value) {
    try {
      if (value === true) {
        window.localStorage.setItem(CLOSED, "1");
      } else if (value === false) {
        window.localStorage.removeItem(CLOSED);
      }
      return window.localStorage.getItem(CLOSED) === "1";
    } catch (error) {
      return value === true; // sans stockage (navigation privée) : il revient à la visite suivante
    }
  }

  function remind(line) {
    if (line.getAttribute("data-ready") === "1") {
      return;
    }
    line.setAttribute("data-ready", "1");
    var touch = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
    line.querySelector("[data-close]").addEventListener("click", function () {
      closed(true);
      line.hidden = true;
    });
    held(line).then(function (hash) {
      if (hash) {
        closed(false);
      }
      line.hidden = Boolean(hash) || !touch || closed();
      line.setAttribute("data-checked", "1");
    });
  }

  function setup(zone) {
    if (zone.getAttribute("data-ready") === "1" || !zone.getAttribute("data-key")) {
      return;
    }
    zone.setAttribute("data-ready", "1");
    if (isIphone() && !("PushManager" in window)) {
      showState(zone, "ios");
      return;
    }
    if (!supported()) {
      showState(zone, "unsupported");
      return;
    }
    if (window.Notification.permission === "denied") {
      showState(zone, "denied");
      return;
    }
    showState(zone, "ready");
    var button = zone.querySelector("[data-activate]");
    button.addEventListener("click", function () {
      activate(zone);
    });
    showActive(zone);
  }

  function start(root) {
    if (!root || !root.querySelectorAll) {
      return;
    }
    if (root.matches && root.matches("#ntf-activate")) {
      setup(root);
    }
    root.querySelectorAll("#ntf-activate").forEach(setup);
    if (root.matches && root.matches("#ntf-reminder")) {
      remind(root);
    }
    root.querySelectorAll("#ntf-reminder").forEach(remind);
    if (root.matches && root.matches(".ntf-devices-hint[data-endpoints]")) {
      hideHint(root);
    }
    root.querySelectorAll(".ntf-devices-hint[data-endpoints]").forEach(hideHint);
  }

  document.addEventListener("htmx:load", function (event) {
    start(event.detail && event.detail.elt ? event.detail.elt : document);
  });
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { start(document); });
  } else {
    start(document);
  }
})();
