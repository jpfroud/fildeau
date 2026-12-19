/* Pastille de la cloche (spec 004, FR-002) : relue toutes les 60 s tant que la page est
   visible, et aussitôt quand elle le redevient. La requête est passive : elle ne prolonge pas
   la session (R17). fetch avec redirect « manual » : une session expirée (redirection vers la
   connexion) ou une erreur garde l'ancienne pastille, jamais la page de connexion dans
   l'en-tête (R7) ; la page suivante mène à la connexion. Le nombre et le texte lu par les
   lecteurs d'écran changent par textContent ; aucun HTML injecté, aucun style en ligne. */
(function () {
  "use strict";

  var PERIOD = 60000;
  var timer = null;

  function bell() {
    return document.querySelector("a.bell[data-bell]");
  }

  function show(data) {
    var link = bell();
    if (!link || !data || typeof data.unread !== "number") {
      return;
    }
    var dot = link.querySelector(".bell-dot");
    var spoken = link.querySelector(".bell-spoken");
    if (dot && typeof data.badge === "string") {
      dot.textContent = data.badge;
      dot.hidden = data.unread === 0;
    }
    if (spoken && typeof data.spoken === "string") {
      spoken.textContent = data.spoken;
    }
  }

  function refresh() {
    var link = bell();
    if (!link || document.visibilityState !== "visible" || !window.fetch) {
      return;
    }
    window.fetch(link.getAttribute("data-bell"), {
      credentials: "same-origin",
      redirect: "manual",
      cache: "no-store",
      headers: {"Accept": "application/json"}
    }).then(function (response) {
      if (response.type === "opaqueredirect" || !response.ok) {
        return null;
      }
      return response.json();
    }).then(show).catch(function () {
      return null;
    });
  }

  function schedule() {
    window.clearInterval(timer);
    timer = null;
    if (document.visibilityState === "visible") {
      timer = window.setInterval(refresh, PERIOD);
    }
  }

  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") {
      refresh();
    }
    schedule();
  });
  schedule();
})();
