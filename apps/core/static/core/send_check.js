/* Formulaires envoyés sans HTMX (liste C2 : R25-12, R43-6, R42-6, R33-12) : juste avant l'envoi,
   une petite requête (5 s au plus) vérifie que le serveur répond et que la session est ouverte.
   Sinon la page reste, avec sa saisie, et une phrase dit quoi faire. La requête ne prolonge pas
   la session et n'écrit rien (accounts:session_state). Sans script, rien ne change ; les
   formulaires HTMX ont leurs propres messages (field.js). Sans eval ni HTML injecté. */
(function () {
  "use strict";

  var script = document.currentScript;
  var STATE = script ? script.getAttribute("data-session-state") : "";
  var WAIT = 5000;
  var MESSAGES = {
    network: "Pas de réseau, ou réseau trop faible\u00a0: rien n'est envoyé. Votre saisie est gardée\u00a0: réessayez.",
    ended: "Votre session est finie\u00a0: reconnectez-vous dans un autre onglet, puis réessayez."
  };
  var HTMX = "[hx-post],[hx-put],[hx-patch],[hx-delete],[hx-get],[data-hx-post],[hx-boost]";
  var cleared = typeof WeakSet === "function" ? new WeakSet() : null;

  function watched(form) {
    if (!STATE || !cleared || !window.fetch || !(form instanceof HTMLFormElement)) {
      return false;
    }
    if ((form.getAttribute("method") || "").toLowerCase() !== "post") {
      return false;
    }
    return !form.closest(HTMX);
  }

  // « ouvert » : la page envoie ; « session finie » ou pas de réponse : elle reste. Toute autre
  // réponse du serveur (une redirection, un refus) le laisse décider, comme sans script.
  function check() {
    var controller = typeof AbortController === "function" ? new AbortController() : null;
    var timer = setTimeout(function () {
      if (controller) {
        controller.abort();
      }
    }, WAIT);
    return fetch(STATE, {
      credentials: "same-origin",
      cache: "no-store",
      redirect: "manual",
      headers: { Accept: "text/plain" },
      signal: controller ? controller.signal : undefined
    }).then(function (response) {
      if (response.status >= 500) {
        return "network";
      }
      if (response.type === "opaqueredirect" || !response.ok) {
        return "open";
      }
      return response.text().then(function (text) {
        return text.trim() === "session finie" ? "ended" : "open";
      });
    }).catch(function () {
      return "network";
    }).then(function (state) {
      clearTimeout(timer);
      return state;
    });
  }

  // La phrase au-dessus des boutons du formulaire, annoncée au lecteur d'écran.
  function note(form, submitter) {
    var element = form.querySelector(".send-check");
    if (!element) {
      element = document.createElement("p");
      element.className = "errors send-check";
      element.setAttribute("role", "alert");
      var anchor = submitter ? submitter.closest(".actions") || submitter : null;
      if (anchor && form.contains(anchor)) {
        anchor.parentNode.insertBefore(element, anchor);
      } else {
        form.appendChild(element);
      }
    }
    return element;
  }

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!watched(form)) {
      return;
    }
    if (cleared.has(form)) {
      cleared.delete(form);
      return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
    if (form.hasAttribute("data-send-checking")) {
      return;
    }
    form.setAttribute("data-send-checking", "");
    var submitter = event.submitter && event.submitter.form === form ? event.submitter : null;
    check().then(function (state) {
      form.removeAttribute("data-send-checking");
      var shown = form.querySelector(".send-check");
      if (state === "open") {
        if (shown) {
          shown.parentNode.removeChild(shown);
        }
        if (typeof form.requestSubmit === "function") {
          cleared.add(form);
          form.requestSubmit(submitter);
        } else {
          form.submit();
        }
        return;
      }
      shown = note(form, submitter);
      shown.textContent = MESSAGES[state];
      shown.scrollIntoView({ block: "nearest" });
    });
  }, true);
})();
