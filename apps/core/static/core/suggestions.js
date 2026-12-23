/* Champs à propositions (P43-3, R05-7, D-740) : demandeur, adresse, lieu, contact, concierge, client
   d'un chantier, « Rattaché à » d'un document. Les flèches vont dans la liste, Entrée prend la ligne
   choisie, Échap ferme ; Entrée n'envoie jamais la page depuis un de ces champs, où un nom à moitié
   tapé irait au répertoire. La liste se ferme quand on passe au champ suivant et revient avec le
   sien. Un seul script pour toutes les pages ; sans lui, les lignes se touchent et se prennent avec
   la touche Tab. Sans eval ni HTML injecté. */
(function () {
  "use strict";

  var pressed = false; // le doigt ou le bouton de la souris est posé
  var last = null; // la liste du dernier champ
  var leaving = []; // les listes à fermer, une fois le geste fini
  var taken = ""; // le sélecteur dont une ligne est prise au clavier : la suite s'y lit aussi

  /* La liste d'un champ : ce que HTMX remplit pendant la frappe. */
  function listOf(field) {
    if (!field || !field.matches || !field.matches("input[hx-get][hx-target^='#']")) {
      return null;
    }
    var list = document.querySelector(field.getAttribute("hx-target"));
    return list && (folds(list) || list.querySelector(".suggestion")) ? list : null;
  }

  /* Une liste de propositions se ferme ; une liste de résultats (« Nouvel entretien ») reste. */
  function folds(list) {
    return list.matches(".suggestions");
  }

  function linesOf(list) {
    return Array.prototype.slice.call(list.querySelectorAll(".suggestion"));
  }

  function chosenIn(list) {
    return list.querySelector(".suggestion.active");
  }

  /* Le lecteur d'écran lit la ligne choisie, le champ garde le clavier. */
  function choose(field, list, line) {
    var before = chosenIn(list);
    if (before) {
      before.classList.remove("active");
    }
    if (!field) {
      return;
    }
    if (!line) {
      field.removeAttribute("aria-activedescendant");
      return;
    }
    line.id = line.id || list.id + "-" + linesOf(list).indexOf(line);
    line.classList.add("active");
    line.scrollIntoView({ block: "nearest" });
    field.setAttribute("aria-activedescendant", line.id);
  }

  /* « … inconnu : il sera ajouté » n'est pas une liste : la phrase reste. Une liste repliée au-dessus
     du champ ne le déplace pas sous le doigt. */
  function close(list) {
    if (!linesOf(list).length) {
      return;
    }
    var field = document.activeElement;
    var before = field ? field.getBoundingClientRect().top : 0;
    choose(null, list, null);
    list.hidden = true;
    var moved = field && field !== document.body ? field.getBoundingClientRect().top - before : 0;
    if (moved) {
      window.scrollBy(0, moved);
    }
  }

  /* Encore dans la liste ou dans un de ses champs ; la nature du lieu la garde aussi. */
  function around(list, element) {
    var picker = list.closest(".picker");
    return list.contains(element) || listOf(element) === list ||
      !!(element && element.type === "radio" && picker && picker.contains(element));
  }

  /* Un autre champ a pris le clavier. « OK » du clavier d'un téléphone n'en choisit aucun : la liste
     reste à toucher. */
  function elsewhere(list) {
    var active = document.activeElement;
    return !!active && active !== document.body && !around(list, active);
  }

  /* Après le geste seulement : une page qui bouge entre l'appui et le relâchement perd le clic. */
  function closeLeft() {
    if (pressed || !leaving.length) {
      return;
    }
    window.setTimeout(function () {
      if (pressed) {
        return; // un autre geste a commencé : à sa fin
      }
      leaving.splice(0).forEach(function (list) {
        if (list.isConnected && elsewhere(list)) {
          close(list);
        }
      });
    }, 0);
  }

  document.addEventListener("pointerdown", function () { pressed = true; }, true);
  ["pointerup", "pointercancel"].forEach(function (name) {
    document.addEventListener(name, function () {
      pressed = false;
      closeLeft();
    }, true);
  });

  document.addEventListener("focusin", function (event) {
    var field = event.target;
    var list = listOf(field);
    if (last && last !== list && !around(last, field)) {
      leaving.push(last);
      last = null;
      closeLeft();
    }
    if (list && folds(list)) {
      last = list;
      list.hidden = false;
      field.setAttribute("aria-autocomplete", "list");
      field.setAttribute("aria-controls", list.id);
    }
  });

  document.addEventListener("focusout", function (event) {
    var list = listOf(event.target);
    if (list) {
      choose(event.target, list, null);
    }
  });

  document.addEventListener("keydown", function (event) {
    var field = event.target;
    var list = listOf(field);
    if (!list || event.isComposing || event.altKey || event.ctrlKey || event.metaKey) {
      return;
    }
    var line = chosenIn(list);
    if (event.key === "Enter") {
      if (line) {
        event.preventDefault();
        var from = list.closest(".picker");
        taken = folds(list) && from ? from.id : "";
        line.click();
      } else if (folds(list)) {
        event.preventDefault();
      }
    } else if ((event.key === "ArrowDown" || event.key === "ArrowUp") && !event.shiftKey) {
      list.hidden = false; // fermée par Échap
      var lines = linesOf(list);
      if (lines.length) {
        event.preventDefault();
        var at = lines.indexOf(line);
        var next = event.key === "ArrowDown" ? at + 1 : (at < 0 ? lines.length : at) - 1;
        choose(field, list, lines[(next + lines.length) % lines.length]);
      }
    } else if (event.key === "Escape" && folds(list) && !list.hidden && linesOf(list).length) {
      event.preventDefault();
      choose(field, list, null);
      list.hidden = true;
    } else if (event.key === "Tab" && folds(list)) {
      // Le champ suivant, pas la première ligne : la liste se ferme derrière lui.
      linesOf(list).forEach(function (one) { one.tabIndex = -1; });
    }
  });

  function answered(event) {
    var list = event.detail && event.detail.target;
    return list && list.matches && folds(list) ? list : null;
  }

  /* Des propositions neuves : rien n'y est encore choisi. */
  document.addEventListener("htmx:beforeSwap", function (event) {
    var list = answered(event);
    if (list) {
      choose(listOf(document.activeElement) === list ? document.activeElement : null, list, null);
      list.hidden = false;
    }
  });

  document.addEventListener("htmx:afterSwap", function (event) {
    // Réponse arrivée après le départ du champ : sa liste ne s'ouvre pas sous le suivant.
    var list = answered(event);
    if (list) {
      list.hidden = linesOf(list).length > 0 && elsewhere(list);
      return;
    }
    // Ligne prise au clavier : le champ a disparu avec elle, « Changer » prend sa place. Les autres
    // sélecteurs de la même réponse (le lieu, après son immeuble) ne prennent pas le clavier.
    var picker = event.target;
    if (!taken || picker.id !== taken) {
      return;
    }
    taken = "";
    var change = picker.querySelector("button");
    if (change && document.activeElement === document.body) {
      change.focus();
    }
  });
})();
