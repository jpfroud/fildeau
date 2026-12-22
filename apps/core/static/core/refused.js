/* Formulaire refusé (liste C2 : R26-1, R28-15, R49-1 ; D-663) : la page va au premier champ
   refusé, même quand le formulaire est en bas de la page, et le message du haut dit combien
   d'éléments sont à corriger, chacun en lien vers son champ. Sans script, chaque erreur reste
   écrite sous son champ et le message en haut du formulaire. Pages revenues d'un envoi sans HTMX
   ou « boosté » ; un message qui a déjà ses liens (rapport du technicien, R-97) les garde.
   Sans HTML injecté. */
(function () {
  "use strict";

  var INVALID = '[aria-invalid="true"]';
  var BANNER = 'div.errors[role="alert"]';

  function clean(text) {
    return (text || "").replace(/\(facultatif\)/g, "").replace(/\s+/g, " ").trim();
  }

  function owner(element) {
    return element.form || element.closest("form");
  }

  // Le champ à rejoindre : pour un groupe de choix, son choix coché, sinon le premier.
  function control(element) {
    if (element.tagName === "FIELDSET") {
      return element.querySelector("input:checked") || element.querySelector("input, select, textarea");
    }
    return element;
  }

  function folded(element) {
    return Boolean(element.closest("details:not([open])"));
  }

  // Les champs refusés du premier formulaire envoyé en POST, dans l'ordre de la page, un par question.
  function refused(root) {
    var nodes = root.querySelectorAll(INVALID);
    var form = null;
    var found = [];
    var names = [];
    for (var index = 0; index < nodes.length; index += 1) {
      var node = nodes[index];
      var mine = owner(node);
      if (!mine || (mine.getAttribute("method") || "").toLowerCase() !== "post" || node.type === "hidden") {
        continue;
      }
      if (!node.getClientRects().length && !folded(node)) {
        continue;
      }
      form = form || mine;
      if (mine !== form) {
        continue;
      }
      var group = node.parentElement ? node.parentElement.closest("fieldset" + INVALID) : null;
      if (group && found.indexOf(group) !== -1) {
        continue;
      }
      if (node.tagName !== "FIELDSET" && node.name) {
        if (names.indexOf(node.name) !== -1) {
          continue;
        }
        names.push(node.name);
      }
      found.push(node);
    }
    return found;
  }

  function label(element) {
    if (element.tagName === "FIELDSET") {
      var legend = element.querySelector("legend");
      return clean(legend ? legend.textContent : "");
    }
    return clean(element.labels && element.labels.length ? element.labels[0].textContent : "");
  }

  function sentences(list) {
    var items = list.querySelectorAll("li");
    if (!items.length) {
      return clean(list.textContent);
    }
    var parts = [];
    for (var index = 0; index < items.length; index += 1) {
      parts.push(clean(items[index].textContent));
    }
    return parts.join(" ");
  }

  // La phrase du champ : celle que le lecteur d'écran lit avec lui, sinon celle écrite dessous.
  function message(element) {
    var ids = (element.getAttribute("aria-describedby") || "").split(/\s+/);
    for (var index = 0; index < ids.length; index += 1) {
      var list = /_error$/.test(ids[index]) ? document.getElementById(ids[index]) : null;
      if (list) {
        return sentences(list);
      }
    }
    var box = element.closest(".field");
    var errors = box ? box.querySelector(".errorlist") : null;
    return errors ? sentences(errors) : "";
  }

  function banner(form) {
    var inside = form.querySelector(BANNER);
    if (inside) {
      return inside;
    }
    var node = form.previousElementSibling;
    for (var step = 0; node && step < 2; step += 1) {
      if (node.matches(BANNER)) {
        return node;
      }
      node = node.previousElementSibling;
    }
    return null;
  }

  function go(element) {
    var target = control(element);
    if (!target) {
      return;
    }
    for (var fold = target.closest("details"); fold; fold = fold.parentElement ? fold.parentElement.closest("details") : null) {
      fold.open = true;
    }
    (element.closest(".field") || element).scrollIntoView({ block: "center" });
    try {
      target.focus({ preventScroll: true });
    } catch (error) {
      target.focus();
    }
  }

  function links(holder, fields) {
    if (!holder || holder.hasAttribute("data-refused") || holder.querySelector("a.error-link")) {
      return;
    }
    holder.setAttribute("data-refused", "");
    var lead = document.createElement("p");
    lead.textContent = fields.length === 1 ? "1\u00a0élément à corriger\u00a0:" : fields.length + "\u00a0éléments à corriger\u00a0:";
    var items = document.createElement("ul");
    items.className = "refused-links";
    fields.forEach(function (field) {
      var target = control(field);
      var name = label(field);
      var why = message(field);
      var link = document.createElement("a");
      link.className = "error-link";
      link.href = "#" + (target && target.id ? target.id : "");
      link.textContent = name && why ? name + "\u00a0: " + why : name || why || "Champ à corriger";
      link.addEventListener("click", function (event) {
        event.preventDefault();
        go(field);
      });
      var item = document.createElement("li");
      item.appendChild(link);
      items.appendChild(item);
    });
    holder.appendChild(lead);
    holder.appendChild(items);
  }

  function run() {
    var fields = refused(document);
    if (!fields.length) {
      return;
    }
    links(banner(owner(fields[0])), fields);
    go(fields[0]);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", run);
  } else {
    run();
  }

  // Envoi « boosté » (rapport du technicien) : la page revenue va aussi au premier champ refusé.
  document.addEventListener("htmx:afterSettle", function (event) {
    var detail = event.detail || {};
    var verb = detail.requestConfig ? String(detail.requestConfig.verb || "").toLowerCase() : "";
    if (detail.boosted && verb && verb !== "get") {
      run();
    }
  });
})();
