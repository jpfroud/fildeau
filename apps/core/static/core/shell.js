/* Menu du compte (D-083) : il se ferme avec Échap ou un clic à côté, comme le tiroir du menu.
   Sans ce fichier, il s'ouvre et se ferme toujours par son bouton (élément details).
   Bouton « Imprimer » ([data-print], récapitulatif d'un chantier, lot F7) : aucun script dans
   la page, la CSP ne change pas ; sans ce fichier, l'impression du navigateur suffit.
   Barre d'onglets qui défile de côté au téléphone (D-352) : l'onglet ouvert est amené en vue ;
   sans ce fichier, on le trouve en faisant défiler la barre. */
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

  // Double authentification (D-379) : au téléphone, le code QR, fait pour un autre appareil,
  // reste replié ; « Copier la clé » ([data-copy]) n'apparaît que si le navigateur sait copier.
  if (window.matchMedia && window.matchMedia("(pointer: coarse)").matches) {
    document.querySelectorAll("details.tf-qr[open]").forEach(function (details) {
      details.open = false;
    });
  }
  if (navigator.clipboard && window.isSecureContext) {
    document.querySelectorAll("[data-copy][hidden]").forEach(function (button) {
      button.hidden = false;
    });
  }
  document.addEventListener("click", function (event) {
    var button = event.target.closest && event.target.closest("[data-copy]");
    var source = button && document.getElementById(button.getAttribute("data-copy"));
    if (!source || !navigator.clipboard) {
      return;
    }
    navigator.clipboard.writeText(source.textContent.replace(/\s+/g, "")).then(function () {
      button.textContent = "Clé copiée";
    });
  });

  document.addEventListener("click", function (event) {
    var button = event.target.closest && event.target.closest("[data-print]");
    if (button) {
      event.preventDefault();
      window.print();
    }
  });

  function showCurrentTabs(root) {
    (root || document).querySelectorAll(".tabs").forEach(function (bar) {
      var current = bar.querySelector("[aria-current]");
      if (!current || bar.scrollWidth <= bar.clientWidth) {
        return;
      }
      var offset = current.getBoundingClientRect().left - bar.getBoundingClientRect().left;
      bar.scrollLeft += offset - (bar.clientWidth - current.offsetWidth) / 2;
    });
  }

  showCurrentTabs();
  // Contenu remplacé par HTMX (navigation renforcée, morceaux de page) : mêmes onglets en vue.
  document.addEventListener("htmx:load", function (event) {
    showCurrentTabs(event.target);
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
