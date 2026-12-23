// « Envoyer le rapport » (rang 9 du plan des manques, D-469) : le rapport PDF part par le
// partage du téléphone ou de l'ordinateur ; sans partage de fichiers, il est téléchargé et un
// message prérempli s'ouvre (adresse du demandeur, objet), le PDF à joindre. Aucun serveur
// d'envoi : seule la date d'envoi est notée au journal de l'intervention.
(function () {
  "use strict";

  // La fiche garde « Rapport envoyé le … par … » (R20-1, D-699) : relu au serveur, qui en a
  // l'heure, une fois l'envoi fini. Sans réponse sûre, la phrase affichée reste.
  function refresh(url) {
    fetch(url, { credentials: "same-origin" })
      .then(function (response) {
        return response.ok && !response.redirected ? response.text() : "";
      })
      .then(
        function (line) {
          Array.prototype.forEach.call(document.querySelectorAll("[data-report-sent]"), function (place) {
            place.textContent = line || place.textContent;
          });
        },
        function () {}
      );
  }

  // R20-T1 : quoi qu'il arrive (réponse qui ne vient pas, partage du système qui ne rend pas la main),
  // la page ne reste jamais bloquée sur « Préparation du rapport… ».
  var LOAD = 60000; // le PDF, même en réseau lent
  var NOTE = 5000; // la note au journal, qui part de toute façon
  var SHARE = 15000; // le partage ouvert : le bouton revient, l'envoi se note s'il finit

  function within(promise, time, late) {
    return new Promise(function (resolve, reject) {
      window.setTimeout(function () {
        late(resolve, reject);
      }, time);
      promise.then(resolve, reject);
    });
  }

  // Un bouton en haut de la fiche (ordinateur) et un dans la carte « Rapport » (téléphone, relecture
  // de la PR 77) : chacun a sa ligne d'état, nommée par « data-status ».
  function setup(button) {
    var status = document.getElementById(button.dataset.status || "");
    var token = button.parentElement.querySelector("input[name=csrfmiddlewaretoken]");
    var label = button.textContent;
    var FAILED = "Le rapport n'a pas pu être préparé.";
    var DOWNLOADED = "Rapport téléchargé : joignez-le au message qui s'ouvre.";
    var UNNOTED = " L'envoi n'a pas pu être noté au journal.";
    var ready = null;
    var busy = false;
    var release = 0;

    // Un échec finit par « Ouvrir la dernière version », la page rouverte (liste C2, D-665).
    function say(text, latest) {
      if (status) {
        status.textContent = text;
        if (latest) {
          var link = document.createElement("a");
          link.href = window.location.pathname + window.location.search;
          link.textContent = "Ouvrir la dernière version";
          status.appendChild(document.createTextNode(" "));
          status.appendChild(link);
        }
      }
    }

    // Sans feuille de partage : le message se rouvre d'un geste si le téléphone ne l'a pas ouvert.
    function offerMessage() {
      if (status) {
        var link = document.createElement("a");
        link.href = button.dataset.mailto;
        link.textContent = "Ouvrir le message";
        status.appendChild(document.createTextNode(" "));
        status.appendChild(link);
      }
    }

    // Vrai seulement si le journal a noté l'envoi (204) : une session terminée renvoie la page de
    // connexion, une erreur rien du tout (revue GStack, I1).
    function note(way) {
      return within(post(way), NOTE, function (resolve) {
        resolve(null);
      });
    }

    function post(way) {
      var data = new FormData();
      data.append("way", way);
      if (token) {
        data.append("csrfmiddlewaretoken", token.value);
      }
      // R20-4 : la note survit à la page qui passe au message (keepalive) ; seule une vraie
      // réponse d'erreur dit « pas noté » (une requête coupée en chemin ne dit rien de sûr).
      return fetch(button.dataset.sentUrl, {
        method: "POST",
        body: data,
        credentials: "same-origin",
        keepalive: true,
      }).then(
        function (response) {
          return response.status === 204;
        },
        function () {
          return null;
        }
      );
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

    // Le PDF lui-même, jamais autre chose : après une session terminée, la page de connexion
    // reçue à sa place n'est ni partagée ni téléchargée (revue GStack, I1).
    function load() {
      return within(pdf(), LOAD, function (resolve, reject) {
        reject(new Error("rapport trop long"));
      });
    }

    function pdf() {
      return fetch(button.dataset.sendReport, { credentials: "same-origin" })
        .then(function (response) {
          var type = response.headers.get("Content-Type") || "";
          if (!response.ok || response.redirected || type.indexOf("application/pdf") !== 0) {
            throw new Error("rapport " + response.status);
          }
          return response.blob();
        })
        .then(function (blob) {
          return new File([blob], button.dataset.file, { type: "application/pdf" });
        });
    }

    function save(file) {
      var url = URL.createObjectURL(file);
      open(url, file.name);
      // Le téléchargement est parti : l'adresse du fichier en mémoire est rendue une minute après.
      window.setTimeout(function () {
        URL.revokeObjectURL(url);
      }, 60000);
    }

    // Sans partage de fichiers : le PDF vérifié est téléchargé, puis le message prérempli s'ouvre,
    // le PDF à y joindre.
    function fallback() {
      return (ready ? Promise.resolve(ready) : load())
        .then(function (file) {
          ready = file;
          save(file);
          var noting = note("message");
          open(button.dataset.mailto);
          say(DOWNLOADED);
          offerMessage();
          return noting;
        })
        .then(function (noted) {
          if (noted === false) {
            say(DOWNLOADED + UNNOTED);
            offerMessage();
          }
        });
    }

    function share(file) {
      var data = { files: [file], title: button.dataset.subject, text: button.dataset.text };
      if (!navigator.canShare(data)) {
        return fallback();
      }
      window.clearTimeout(release);
      release = window.setTimeout(function () {
        if (busy) {
          busy = false;
          button.disabled = false;
          say("");
        }
      }, SHARE);
      return navigator
        .share(data)
        .then(function () {
          button.textContent = label;
          return note("partage");
        })
        .then(function (noted) {
          say("Rapport partagé." + (noted === false ? UNNOTED : ""));
        });
    }

    function idle() {
      window.clearTimeout(release);
      busy = false;
      button.disabled = false;
      refresh(button.dataset.sentUrl);
    }

    button.hidden = false;
    button.addEventListener("click", function () {
      if (busy) {
        return;
      }
      // Un seul envoi à la fois : un second toucher pendant la préparation ou le partage ne fait rien.
      busy = true;
      button.disabled = true;
      var step;
      if (typeof navigator.canShare !== "function" || typeof navigator.share !== "function") {
        say("Préparation du rapport…");
        step = fallback();
      } else if (ready) {
        step = share(ready);
      } else {
        say("Préparation du rapport…");
        step = load().then(function (file) {
          ready = file;
          return share(file);
        });
      }
      step.then(idle, function (error) {
        var name = error && error.name;
        if (name === "AbortError") {
          say("");
        } else if (name === "NotAllowedError" && ready) {
          // Safari : le partage doit suivre le toucher ; le PDF est prêt pour un second toucher.
          button.textContent = "Partager le rapport";
          say("Rapport prêt : touchez « Partager le rapport ».");
        } else if (ready) {
          // Partage du fichier refusé autrement : le message prérempli et le PDF téléchargé.
          fallback().then(idle, function () {
            idle();
            say(FAILED, true);
          });
          return;
        } else {
          say(FAILED, true);
        }
        idle();
      });
    });
  }

  Array.prototype.forEach.call(document.querySelectorAll("[data-send-report]"), setup);
})();
