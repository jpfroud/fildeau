/* Menu du compte (D-083) : il se ferme avec Échap ou un clic à côté, comme le tiroir du menu.
   Sans ce fichier, il s'ouvre et se ferme toujours par son bouton (élément details).
   Bouton « Imprimer » ([data-print], récapitulatif d'un chantier, lot F7) : aucun script dans
   la page, la CSP ne change pas ; sans ce fichier, l'impression du navigateur suffit.
   Barre d'onglets qui défile de côté au téléphone (D-352) : l'onglet ouvert est amené en vue ;
   sans ce fichier, on le trouve en faisant défiler la barre.
   Encadré de confirmation (D-392) : « Annuler » ([data-close]) referme l'encadré, ou Échap ; sans
   ce fichier, le lien recharge la page, encadré fermé.
   Ce qui s'ouvre sous un bouton ou sous un champ vient à l'écran (D-766, D-767) ; sans ce fichier,
   on fait défiler la page.
   Bouton qui remplit un champ ([data-fill], étapes habituelles d'une nouvelle étape, relecture
   iOS R-139) : le nom écrit sur le bouton passe dans le champ ; sans ce fichier, on le tape.
   Export ([data-export], recette R22-10, D-822) : « Préparation du fichier… » jusqu'à l'arrivée du
   fichier ; sans ce fichier, le lien télécharge sans rien dire. */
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
  // reste replié ; pas sur une tablette, dès 768 px, où on le scanne avec son téléphone (TAB-F9).
  // « Copier la clé » ([data-copy]) n'apparaît que si le navigateur sait copier.
  var tablet = "(min-width: 768px) and (min-height: 600px)";  // pas un téléphone couché
  if (window.matchMedia && window.matchMedia("(pointer: coarse)").matches &&
      !window.matchMedia(tablet).matches) {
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
    }, function () {
      button.textContent = "Copie impossible : recopiez la clé";
    });
  });

  // Export : un témoin (cookie d'une minute, sans valeur) posé au toucher, retiré par la réponse qui
  // apporte le fichier (ExportMarkMiddleware). Le bouton ne se touche plus tant qu'il est là ; il
  // se libère au bout d'une minute, et au retour sur la page après un refus.
  var MARK = "fildeau-export";
  var preparing = [];
  var watch = null;

  function mark(seconds) {
    document.cookie = MARK + "=1; path=/; max-age=" + seconds + "; samesite=lax" +
      (window.location.protocol === "https:" ? "; secure" : "");
  }

  function release() {
    window.clearInterval(watch);
    watch = null;
    preparing.splice(0).forEach(function (item) {
      item.link.textContent = item.text;
      item.link.removeAttribute("aria-disabled");
      item.link.removeAttribute("aria-busy");
    });
  }

  document.addEventListener("click", function (event) {
    var link = event.target.closest && event.target.closest("a[data-export]");
    if (!link) {
      return;
    }
    if (link.getAttribute("aria-disabled") === "true") {
      event.preventDefault();
      return;
    }
    if (event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) {
      return;
    }
    mark(60);
    if (document.cookie.indexOf(MARK + "=") === -1) {
      return; // témoins refusés par le navigateur : rien ne dirait la fin
    }
    preparing.push({ link: link, text: link.textContent });
    link.setAttribute("aria-live", "polite");
    link.setAttribute("aria-disabled", "true");
    link.setAttribute("aria-busy", "true");
    // Après le départ du lien : le toucher en cours garde son adresse et son nom.
    window.setTimeout(function () {
      if (link.getAttribute("aria-busy") === "true") {
        link.textContent = "Préparation du fichier…";
      }
    }, 0);
    watch = watch || window.setInterval(function () {
      if (document.cookie.indexOf(MARK + "=") === -1) {
        release();
      }
    }, 250);
  });
  window.addEventListener("pageshow", function (event) {
    if (event.persisted && preparing.length) {
      mark(0);
      release();
    }
  });

  // Phase de capture : le lien ne part ni vers la page ni par HTMX (formulaire renforcé).
  document.addEventListener("click", function (event) {
    var link = event.target.closest && event.target.closest("[data-close]");
    var box = link && link.closest("details");
    if (!box) {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    box.open = false;
    box.querySelector("summary").focus();
  }, true);

  // Recette R02-3, R32-5, R39-10 : « box » vient à l'écran, au-dessus du clavier, des onglets et de la
  // barre du bouton principal ; la page défile juste ce qu'il faut, « kept » reste en vue. Une barre
  // posée à sa place dans la page, plus haut que « box », ne cache rien.
  function bringUp(box, kept) {
    var view = window.visualViewport;
    var top = view ? view.offsetTop : 0;
    var floor = view ? top + view.height : window.innerHeight;
    var bottom = box.getBoundingClientRect().bottom;
    document.querySelectorAll(".tabbar, .field-actions, .request-actions, .urg-form > .actions").forEach(function (bar) {
      var place = bar.getBoundingClientRect();
      var after = box.compareDocumentPosition(bar) & Node.DOCUMENT_POSITION_FOLLOWING;
      if (after && place.height && place.top < bottom && getComputedStyle(bar).visibility !== "hidden") {
        floor = Math.min(floor, place.top);
      }
    });
    var lid = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;
    var hidden = bottom + 12 - floor;
    var room = kept.getBoundingClientRect().top - top - Math.max(lid, 12);
    var calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (hidden > 0 && room > 0) {
      window.scrollBy({ top: Math.min(hidden, room), behavior: calm ? "auto" : "smooth" });
    }
  }

  // Phase de capture : « toggle » ne remonte pas jusqu'au document. data-bring : une partie sans
  // question (« ⋯ » d'une étape, D-803) ; son bouton reste en vue.
  document.addEventListener("toggle", function (event) {
    var part = event.target;
    var form = part.open && part.querySelector(":scope > form");
    if (form && form.querySelector("[data-close]")) {
      bringUp(form, form);
    } else if (part.open && part.matches("details[data-bring]")) {
      bringUp(part.lastElementChild, part.firstElementChild);
    }
  }, true);

  document.addEventListener("htmx:afterSettle", function (event) {
    var list = event.target;
    var field = document.activeElement;
    var picker = field && field.closest(".picker");
    if (picker && list.matches(".suggestions") && picker.contains(list) && list.firstElementChild) {
      bringUp(list.querySelector("li") || list, field);
    }
  });

  document.addEventListener("click", function (event) {
    var button = event.target.closest && event.target.closest("[data-fill]");
    var field = button && document.getElementById(button.getAttribute("data-fill"));
    if (!field) {
      return;
    }
    field.value = button.getAttribute("data-value");
    field.dispatchEvent(new Event("input", { bubbles: true }));
    field.focus();
  });

  document.addEventListener("click", function (event) {
    var button = event.target.closest && event.target.closest("[data-print]");
    if (button) {
      event.preventDefault();
      window.print();
    }
  });

  function showCurrentTabs(root) {
    var scope = root || document;
    var bars = Array.prototype.slice.call(scope.querySelectorAll(".tabs"));
    // Une barre remplacée seule (hx-select-oob, onglets de Documents) est elle-même la cible de
    // htmx:load : querySelectorAll ne cherche que dans ses enfants.
    if (scope.matches && scope.matches(".tabs")) {
      bars.push(scope);
    }
    bars.forEach(function (bar) {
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

  // Moment d'un rendez-vous (recette R25-6, D-627) : « Toute la journée », « Matin » ou
  // « Après-midi » vident et désactivent les heures, cachées : elles ne sont plus envoyées ;
  // « Heures précises » les rend. Sans script, le serveur ignore ces heures cachées.
  function syncSlotTimes(form) {
    var chosen = form.querySelector('input[name="slot"]:checked');
    if (!chosen) {
      return;
    }
    var precise = chosen.value === "heure";
    form.querySelectorAll('.slot-times input[name="start_time"], .slot-times input[name="end_time"]').forEach(function (field) {
      if (!precise) {
        field.value = "";
      }
      field.disabled = !precise;
    });
  }
  document.addEventListener("change", function (event) {
    var target = event.target;
    if (target.name === "slot" && target.form && target.form.querySelector(".slot-times")) {
      syncSlotTimes(target.form);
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
    document.querySelectorAll("details[open]").forEach(function (box) {
      if (box.querySelector(":scope > form [data-close]") && box.contains(document.activeElement)) {
        box.open = false;
        box.querySelector("summary").focus();
      }
    });
  });
})();
