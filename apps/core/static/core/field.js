/* Formulaires envoyés par HTMX (D-040) : un message clair quand l'envoi n'aboutit pas.
   L'écran ne change pas : la saisie et les photos choisies restent, et le jeton d'envoi
   garantit qu'un nouvel essai n'enregistre rien deux fois. Sans eval ni HTML injecté. */
(function () {
  "use strict";

  var KEPT = " Votre saisie est gardée : réessayez. Rien ne sera enregistré deux fois.";
  var MESSAGES = {
    network: "Pas de réseau, ou réseau trop faible : l'enregistrement n'est pas confirmé." + KEPT,
    timeout: "Le réseau est trop lent : l'enregistrement n'est pas confirmé." + KEPT,
    tooLarge: "Envoi trop lourd : choisissez moins de photos à la fois.",
    gone: "Vous n'avez plus accès à cette intervention : revenez à « Mon planning ».",
    server: "Le serveur n'a pas pu enregistrer pour l'instant." + KEPT
  };

  function formOf(event) {
    var element = event.detail && event.detail.elt;
    if (!element) {
      return null;
    }
    return element.tagName === "FORM" ? element : element.closest("form");
  }

  function slot(form, name) {
    return form ? form.querySelector("[data-" + name + "]") : null;
  }

  function show(event, text) {
    var target = slot(formOf(event), "send-error");
    if (target) {
      target.textContent = text;
      target.hidden = false;
    }
  }

  document.addEventListener("htmx:beforeRequest", function (event) {
    var form = formOf(event);
    var target = slot(form, "send-error");
    var sending = slot(form, "sending");
    if (target) {
      target.hidden = true;
      target.textContent = "";
    }
    if (sending) {
      sending.textContent = "Envoi en cours…";
    }
  });

  document.addEventListener("htmx:sendError", function (event) {
    show(event, MESSAGES.network);
  });

  document.addEventListener("htmx:timeout", function (event) {
    show(event, MESSAGES.timeout);
  });

  document.addEventListener("htmx:responseError", function (event) {
    var status = event.detail.xhr ? event.detail.xhr.status : 0;
    var text = MESSAGES.server;
    if (status === 413) {
      text = MESSAGES.tooLarge;
    } else if (status === 403 || status === 404) {
      text = MESSAGES.gone;
    }
    show(event, text);
  });

  /* Photos : avancement de l'envoi, utile sur un réseau lent. */
  document.addEventListener("htmx:xhr:progress", function (event) {
    var sending = slot(formOf(event), "sending");
    var detail = event.detail || {};
    if (sending && detail.lengthComputable && detail.total > 0) {
      sending.textContent = "Envoi en cours… " + Math.floor((100 * detail.loaded) / detail.total) + " %";
    }
  });
})();
