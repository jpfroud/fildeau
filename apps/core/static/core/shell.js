/* Menu du compte (D-083) : il se ferme avec Échap ou un clic à côté, comme le tiroir du menu.
   Sans ce fichier, il s'ouvre et se ferme toujours par son bouton (élément details).
   Bouton « Imprimer » ([data-print], récapitulatif d'un chantier, lot F7) : aucun script dans
   la page, la CSP ne change pas ; sans ce fichier, l'impression du navigateur suffit. */
(function () {
  "use strict";

  function openMenus() {
    return document.querySelectorAll("details.account-menu[open]");
  }

  // pointerdown plutôt que click : Safari sur iPhone n'envoie pas toujours le clic d'une zone
  // sans lien jusqu'au document.
  document.addEventListener("pointerdown", function (event) {
    openMenus().forEach(function (menu) {
      if (!menu.contains(event.target)) {
        menu.open = false;
      }
    });
  });

  document.addEventListener("click", function (event) {
    var button = event.target.closest && event.target.closest("[data-print]");
    if (button) {
      event.preventDefault();
      window.print();
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") {
      return;
    }
    openMenus().forEach(function (menu) {
      var focusInside = menu.contains(document.activeElement);
      menu.open = false;
      if (focusInside) {
        menu.querySelector("summary").focus();
      }
    });
  });
})();
