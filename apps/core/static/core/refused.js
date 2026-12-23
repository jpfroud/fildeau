/* Formulaire refusé (liste C2 : R26-1, R28-15, R49-1 ; D-663) : la page va au premier champ
   refusé, même quand le formulaire est en bas de la page, et le message du haut dit combien
   d'éléments sont à corriger, chacun en lien vers son champ. Sans script, chaque erreur reste
   écrite sous son champ et le message en haut du formulaire. Pages revenues d'un envoi sans HTMX
   ou « boosté » ; un message qui a déjà ses liens (rapport du technicien, R-97) les garde.
   Un champ corrigé perd aussitôt son message, son cadre rouge et son lien en haut (R13-2), la
   signature au doigt comprise, un choix dans un tableau aussi ; un champ caché ou retiré par un
   autre choix perd son lien, qui ne mènerait nulle part (R05-T1, R60-6) ; quand plus rien n'est à corriger,
   le message du haut part s'il ne disait que cela (R06-9). Un refus sans champ à corriger amène à
   son message (P43-5). Sans HTML injecté. */
(function () {
  "use strict";

  var INVALID = '[aria-invalid="true"]';
  var BANNER = 'div.errors[role="alert"]';
  var linked = typeof WeakMap === "function" ? new WeakMap() : null;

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

  // Les liens du haut, chacun avec son champ : ceux de ce script, et ceux qu'un gabarit écrit
  // lui-même (« data-field », rapport du technicien).
  var tracked = [];

  // Le champ tel qu'il est maintenant sur la page : un sélecteur rechargé en a un autre.
  function present(entry) {
    var field = entry.field;
    if (!field.isConnected && field.id) {
      field = document.getElementById(field.id) || field;
    } else if (!field.isConnected && field.name && entry.form) {
      field = entry.form.querySelector('[name="' + field.name + '"]') || field;
    }
    if (field !== entry.field && linked) {
      linked.set(field, entry.item);
    }
    entry.field = field;
    return field.isConnected;
  }

  // La signature est un champ caché : c'est son cadre qui se voit.
  function visible(field) {
    var seen = field.type === "hidden" ? (field.form && field.form.querySelector("[data-signature]")) || field : field;
    return Boolean(seen.getClientRects().length) || folded(seen);
  }

  function drop(item) {
    var items = item.parentNode;
    if (!items) {
      return;
    }
    items.removeChild(item);
    if (items.classList.contains("refused-links")) {
      count(items);
    } else if (!items.querySelector("a.error-link")) {
      settled(items);
    }
  }

  function sweep() {
    tracked = tracked.filter(function (entry) {
      if (!entry.item.isConnected) {
        return false;
      }
      if (present(entry) && visible(entry.field)) {
        return true;
      }
      drop(entry.item);
      return false;
    });
  }

  // Le bandeau du rapport est hors de son formulaire : le champ se retrouve par son nom.
  function written() {
    Array.prototype.forEach.call(document.querySelectorAll("a.error-link[data-field]"), function (link) {
      var name = link.getAttribute("data-field");
      Array.prototype.some.call(document.forms, function (form) {
        var field = Array.prototype.filter.call(form.elements, function (element) {
          return element.name === name;
        })[0];
        if (field) {
          tracked.push({ field: field, form: form, item: link.closest("p"), name: name });
        }
        return Boolean(field);
      });
    });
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
        go(document.contains(field) ? field : document.getElementById(field.id) || field);
      });
      var item = document.createElement("li");
      item.appendChild(link);
      items.appendChild(item);
      if (linked) {
        linked.set(field, item);
      }
      tracked.push({ field: field, form: owner(field), item: item });
    });
    holder.appendChild(lead);
    holder.appendChild(items);
  }

  // Plus rien à corriger : le message du haut part s'il ne disait que « corrigez… » (R06-9) ; un
  // autre message (une version plus récente, par exemple) reste.
  function settled(holder) {
    if (!holder || !holder.parentNode || !holder.matches(BANNER)) {
      return;
    }
    var rest = holder.children;
    for (var index = 0; index < rest.length; index += 1) {
      if (rest[index].tagName !== "P" || !/corrigez/i.test(rest[index].textContent)) {
        return;
      }
    }
    holder.parentNode.removeChild(holder);
  }

  function count(items) {
    var left = items.querySelectorAll("li").length;
    var lead = items.previousElementSibling;
    if (!left) {
      var holder = items.parentNode;
      if (lead && lead.tagName === "P") {
        lead.parentNode.removeChild(lead);
      }
      holder.removeChild(items);
      settled(holder);
    } else if (lead && lead.tagName === "P") {
      lead.textContent = left === 1 ? "1\u00a0élément à corriger\u00a0:" : left + "\u00a0éléments à corriger\u00a0:";
    }
  }

  function unmark(element, gone) {
    var described = (element.getAttribute("aria-describedby") || "").split(/\s+/).filter(Boolean);
    // Le message lié au champ (« id_x_error » de Django, « x-error » d'un gabarit) part avec lui.
    described.forEach(function (id) {
      if (/[_-]error$/.test(id)) {
        gone.push(id);
      }
    });
    var rest = described.filter(function (id) {
      return !/[_-]error$/.test(id);
    });
    if (rest.length) {
      element.setAttribute("aria-describedby", rest.join(" "));
    } else {
      element.removeAttribute("aria-describedby");
    }
    element.removeAttribute("aria-invalid");
    var item = linked ? linked.get(element) : null;
    if (item) {
      drop(item);
    }
  }

  // R13-2 : un champ corrigé (ou la signature tracée) perd son message, son cadre et son lien.
  function corrected(target) {
    if (!target || !target.closest) {
      return;
    }
    var form = target.form || target.closest("form");
    var gone = [];
    var holders = [];
    // Les liens écrits par le gabarit partent avec la faute de leur champ.
    tracked.forEach(function (entry) {
      if (entry.name && entry.name === target.name && entry.form === form) {
        drop(entry.item);
      }
    });
    // Un choix parmi plusieurs : la faute est celle du groupe, chaque rond la portait (R60-6).
    if (form && target.type === "radio" && target.matches(INVALID)) {
      Array.prototype.forEach.call(form.elements, function (other) {
        if (other.name === target.name && other !== target && other.matches(INVALID)) {
          holders.push(other);
        }
      });
      gone.push("id_" + target.name + "_error");
    }
    if (target.matches(INVALID)) {
      holders.push(target);
    }
    var group = target.closest("fieldset" + INVALID);
    if (group) {
      holders.push(group);
    }
    holders.forEach(function (holder) {
      unmark(holder, gone);
    });
    if (target.id) {
      gone.push(target.id + "_error");
    }
    var box = target.closest(".field");
    var framed = box && box.classList.contains("has-error");
    if (!holders.length && !framed && !(target.name === "strokes" && form)) {
      return;
    }
    gone.forEach(function (id) {
      var list = document.getElementById(id);
      // Le message d'un champ : la liste de Django, ou l'encadré d'un gabarit (jamais celui du haut).
      var own = list && (list.classList.contains("errorlist") ||
        (list.classList.contains("errors") && list.getAttribute("role") !== "alert"));
      if (own) {
        list.parentNode.removeChild(list);
      }
    });
    if (framed) {
      box.classList.remove("has-error");
      box.querySelectorAll(".errorlist").forEach(function (list) {
        list.parentNode.removeChild(list);
      });
    }
    if (target.name === "strokes" && form) {
      form.querySelectorAll(".signature-pad.is-invalid").forEach(function (pad) {
        pad.classList.remove("is-invalid");
      });
    }
  }

  // Les photos choisies ont leur propre règle (photo_pick.js : le message part quand une photo
  // est là et qu'aucune refusée ne reste) : une photo de plus n'y efface rien.
  function ownRule(target) {
    return Boolean(
      target && target.type === "file" && target.closest && target.closest("form[data-photo-pick]")
    );
  }

  ["input", "change"].forEach(function (type) {
    document.addEventListener(type, function (event) {
      if (!ownRule(event.target)) {
        corrected(event.target);
      }
      if (tracked.length) {
        setTimeout(sweep, 0); // une fois la page mise à jour par ce choix
      }
    }, true);
  });
  // La signature tracée au doigt : son champ caché est rempli à la fin du trait.
  document.addEventListener("pointerup", function (event) {
    var pad = event.target && event.target.closest ? event.target.closest("[data-signature]") : null;
    var form = pad ? pad.closest("form") : null;
    var strokes = form ? form.querySelector("input[name='strokes']") : null;
    if (strokes) {
      setTimeout(function () {
        if (strokes.value) {
          corrected(strokes);
        }
      }, 0);
    }
  }, true);

  // P43-5 : refus sans champ à corriger (règle d'ensemble, version plus récente) : la page va à
  // son message, même quand le formulaire est en bas de la page.
  function reveal() {
    for (var index = 0; index < document.forms.length; index += 1) {
      var form = document.forms[index];
      var holder = (form.getAttribute("method") || "").toLowerCase() === "post" ? banner(form) : null;
      if (holder && holder.getClientRects().length) {
        holder.setAttribute("tabindex", "-1");
        holder.scrollIntoView({ block: "center" });
        try {
          holder.focus({ preventScroll: true });
        } catch (error) {
          holder.focus();
        }
        return;
      }
    }
  }

  function run() {
    var fields = refused(document);
    tracked = [];
    written();
    if (!fields.length) {
      reveal();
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
    sweep(); // un sélecteur rechargé (demandeur, immeuble) a pu retirer ses champs
    var verb = detail.requestConfig ? String(detail.requestConfig.verb || "").toLowerCase() : "";
    if (detail.boosted && verb && verb !== "get") {
      run();
    }
  });
})();
