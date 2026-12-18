/* Menu du compte (D-083) : il se ferme avec Échap ou un clic à côté, comme le tiroir du menu.
   Sans ce fichier, il s'ouvre et se ferme toujours par son bouton (élément details). */
(function () {
  "use strict";

  function openMenus() {
    return document.querySelectorAll("details.account-menu[open]");
  }

  document.addEventListener("click", function (event) {
    openMenus().forEach(function (menu) {
      if (!menu.contains(event.target)) {
        menu.open = false;
      }
    });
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
