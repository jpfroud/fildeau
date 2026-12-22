/* Sélecteurs du répertoire (« Nouvelle intervention », bon reçu, correction). Sans ce fichier, tout
   reste possible à la main ; le serveur refait chaque contrôle. Sans eval ni HTML injecté. */

/* « C'est le demandeur (Mme Modèle, 079 000 60 01) » de « Contact sur place » (R05-5, R05-6,
   D-735) : la case nomme le demandeur choisi ou écrit. Elle se coche d'avance pour un particulier,
   sauf si un contact est déjà écrit, et se décoche pour un autre type ; à la main, elle reste comme
   on l'a laissée tant que le type ne change pas. Une saisie gardée sur l'appareil (D-662) la remet
   comme elle était. */
(function () {
  "use strict";

  var box = document.querySelector("input[name=contact_is_requester]");
  var who = document.querySelector("[data-requester]");
  if (!box || !box.form || !who) {
    return;
  }

  function input(name) {
    return box.form.querySelector("[name=" + name + "]");
  }

  function written(name) {
    var field = input(name);
    return field ? field.value.replace(/\s+/g, " ").trim() : "";
  }

  function requester() {
    var chosen = input("requester_id");
    if (chosen && chosen.value) {
      return chosen.dataset;
    }
    return {
      name: written("requester_name"),
      phone: written("requester_phone"),
      kind: written("requester_kind")
    };
  }

  var kind = requester().kind;

  // Remis par core/send_check.js, pas par la personne : la case revient de la même façon.
  function putBack(event) {
    if (!event || !box.form.querySelector(".send-kept")) {
      return false;
    }
    var request = event.detail && event.detail.requestConfig;
    return request ? !request.triggeringEvent : !event.isTrusted;
  }

  function refresh(event) {
    var person = requester();
    var told = [person.name, person.phone].filter(Boolean).join(", ");
    who.textContent = told ? " (" + told + ")" : "";
    if (person.kind === kind) {
      return;
    }
    kind = person.kind;
    if (!putBack(event)) {
      box.checked = kind === box.dataset.tickedFor &&
        !written("contact_id") && !written("contact_name") && !written("contact_phone");
    }
  }

  function typed(event) {
    if (event.target.name && event.target.name.indexOf("requester_") === 0) {
      refresh(event);
    }
  }

  box.form.addEventListener("input", typed);
  box.form.addEventListener("change", typed);
  document.addEventListener("htmx:afterSwap", refresh); // un demandeur choisi, ou « Changer »
  refresh(); // retour en arrière : le navigateur a pu garder ce qui était écrit
})();
