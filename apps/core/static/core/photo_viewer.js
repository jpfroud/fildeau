/* La photo en grand (D-679). Sans ce script, la page n'a que des liens. Il ajoute les flèches et
   « Échap » au clavier, le glissement du doigt, et un historique court : passer d'une photo à
   l'autre ne s'y ajoute pas, et « Fermer » revient à la page d'avant, à l'endroit quitté. */
(function () {
  "use strict";

  var CAME_FROM = "fildeau-photo"; // cet onglet a ouvert la photo depuis une page de Fildeau
  var close = document.querySelector("[data-viewer-close]");
  var photo = document.querySelector(".viewer-photo");

  function remember() {
    var before = null;
    try {
      before = document.referrer ? new URL(document.referrer) : null;
    } catch (error) {
      before = null;
    }
    try {
      if (!before || before.origin !== window.location.origin) {
        window.sessionStorage.removeItem(CAME_FROM);
      } else if (!/\/voir\/$/.test(before.pathname)) {
        window.sessionStorage.setItem(CAME_FROM, "1");
      }
      return window.sessionStorage.getItem(CAME_FROM) === "1";
    } catch (error) {
      return false; // stockage refusé : « Fermer » suit son lien
    }
  }

  var fromHere = remember();

  function leave() {
    if (close.getAttribute("data-viewer-close") === "lien") {
      window.location.replace(close.href); // une conversation : au message de la photo
    } else if (fromHere && window.history.length > 1) {
      window.history.back();
    } else {
      window.location.assign(close.href);
    }
  }

  function go(link) {
    if (link) {
      window.location.replace(link.href);
    }
  }

  function side(name) {
    return document.querySelector('a[rel="' + name + '"]');
  }

  function plain(event) {
    return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
  }

  document.addEventListener("click", function (event) {
    var link = event.target.closest && event.target.closest("a");
    if (!link || !plain(event)) {
      return;
    }
    if (link === close) {
      event.preventDefault();
      leave();
    } else if (link.closest(".viewer-nav")) {
      event.preventDefault();
      go(link);
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.metaKey || event.ctrlKey || event.altKey) {
      return;
    }
    if (event.key === "Escape") {
      leave();
    } else if (event.key === "ArrowLeft") {
      go(side("prev"));
    } else if (event.key === "ArrowRight") {
      go(side("next"));
    }
  });

  /* Un doigt qui glisse de côté ; deux doigts, ou une photo agrandie, restent à la photo. */
  var start = null;

  function enlarged() {
    return !!(window.visualViewport && window.visualViewport.scale > 1.05);
  }

  if (photo) {
    photo.addEventListener("touchstart", function (event) {
      var one = event.touches.length === 1 && !enlarged();
      start = one ? { x: event.touches[0].clientX, y: event.touches[0].clientY } : null;
    }, { passive: true });
    photo.addEventListener("touchend", function (event) {
      if (!start || enlarged()) {
        return;
      }
      var end = event.changedTouches[0];
      var across = end.clientX - start.x;
      var along = end.clientY - start.y;
      start = null;
      if (Math.abs(across) > 60 && Math.abs(across) > 2 * Math.abs(along)) {
        go(side(across < 0 ? "next" : "prev"));
      }
    }, { passive: true });
  }
})();
