// « Envoyer le rapport » (rang 9 du plan des manques, D-469) : le rapport PDF part par le
// partage du téléphone ou de l'ordinateur ; sans partage de fichiers, il est téléchargé et un
// message prérempli s'ouvre (adresse du demandeur, objet), le PDF à joindre. Aucun serveur
// d'envoi : seule la date d'envoi est notée au journal de l'intervention.
(function () {
  "use strict";
  var button = document.querySelector("[data-send-report]");
  if (!button) {
    return;
  }
  var status = document.querySelector("[data-send-report-status]");
  var token = button.parentElement.querySelector("input[name=csrfmiddlewaretoken]");
  var label = button.textContent;
  var ready = null;
  var busy = false;

  function say(text) {
    if (status) {
      status.textContent = text;
    }
  }

  function note(way) {
    var data = new FormData();
    data.append("way", way);
    if (token) {
      data.append("csrfmiddlewaretoken", token.value);
    }
    return fetch(button.dataset.sentUrl, {
      method: "POST",
      body: data,
      credentials: "same-origin",
    }).catch(function () {
      return null;
    });
  }

  function open(href, name) {
    var link = document.createElement("a");
    link.href = href;
    if (name) {
      link.download = name;
    }
    link.hidden = true;
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  // Sans partage de fichiers : le PDF téléchargé, puis le message prérempli.
  function fallback() {
    open(button.dataset.sendReport, button.dataset.file);
    open(button.dataset.mailto);
    note("message");
    say("Rapport téléchargé : joignez-le au message qui s'ouvre.");
  }

  function load() {
    return fetch(button.dataset.sendReport, { credentials: "same-origin" })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("rapport " + response.status);
        }
        return response.blob();
      })
      .then(function (blob) {
        return new File([blob], button.dataset.file, { type: "application/pdf" });
      });
  }

  function share(file) {
    var data = { files: [file], title: button.dataset.subject, text: button.dataset.text };
    if (!navigator.canShare(data)) {
      fallback();
      return Promise.resolve();
    }
    return navigator.share(data).then(function () {
      button.textContent = label;
      note("partage");
      say("Rapport partagé.");
    });
  }

  function idle() {
    busy = false;
    button.disabled = false;
  }

  button.hidden = false;
  button.addEventListener("click", function () {
    if (busy) {
      return;
    }
    if (typeof navigator.canShare !== "function" || typeof navigator.share !== "function") {
      fallback();
      return;
    }
    // Un seul envoi à la fois : un second toucher pendant la préparation ou le partage ne fait rien.
    busy = true;
    button.disabled = true;
    var step;
    if (ready) {
      step = share(ready);
    } else {
      say("Préparation du rapport…");
      step = load().then(function (file) {
        ready = file;
        return share(file);
      });
    }
    step.then(idle, function (error) {
      idle();
      var name = error && error.name;
      if (name === "AbortError") {
        say("");
      } else if (name === "NotAllowedError" && ready) {
        // Safari : le partage doit suivre le toucher ; le PDF est prêt pour un second toucher.
        button.textContent = "Partager le rapport";
        say("Rapport prêt : touchez « Partager le rapport ».");
      } else if (!ready) {
        say("Le rapport n'a pas pu être préparé : réessayez.");
      } else {
        fallback();
      }
    });
  });
})();
