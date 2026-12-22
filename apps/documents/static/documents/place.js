// « Rattaché à » en tapant (R52-2, D-692). Un refus fait perdre les fichiers choisis : le
// navigateur ne les rend jamais. Avant l'envoi, la page demande donc au serveur si le texte tapé
// désigne un seul endroit. Oui : l'envoi part. Non : les lignes à toucher s'affichent, et les
// fichiers restent. Sans ce script, le serveur refait le même contrôle après l'envoi.
(function () {
  "use strict";
  var form = document.querySelector("form.doc-form");
  if (!form || !window.htmx || typeof form.requestSubmit !== "function") {
    return;
  }
  var OFFLINE = "Pas de réseau, ou réseau trop faible\u00a0: rien n'est envoyé, vos fichiers restent choisis. Réessayez.";
  var asking = false;

  // Le champ de recherche, seulement s'il décide : le rond choisi et aucune ligne touchée.
  function undecided() {
    var round = form.querySelector('input[name="rattachement"][value="recherche"]');
    var field = form.querySelector('input[name="recherche"]');
    return round && round.checked && field ? field : null;
  }

  function offline() {
    var aid = document.getElementById("suggest-place");
    if (aid) {
      aid.textContent = OFFLINE;
    }
  }

  form.addEventListener("submit", function (event) {
    var field = undecided();
    if (!field) {
      return;
    }
    event.preventDefault();
    if (asking) {
      return;
    }
    asking = true;
    var submitter = event.submitter || undefined;
    window.htmx
      .ajax("GET", field.getAttribute("data-check"), {
        target: "#picker-place",
        swap: "outerHTML",
        values: { recherche: field.value }
      })
      .then(function () {
        asking = false;
        if (field.isConnected) {
          offline(); // aucune réponse lisible : rien n'a été remplacé
        } else if (!undecided()) {
          form.requestSubmit(submitter);
        }
        // Sinon le champ, en rouge, a repris le clavier (autofocus) avec les lignes à toucher.
      })
      .catch(function () {
        asking = false;
        offline();
      });
  });
})();
