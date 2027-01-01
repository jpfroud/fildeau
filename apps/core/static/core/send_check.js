/* Formulaires (liste C2) : deux règles communes aux pages avec un compte. Sans script, rien ne
   change. Sans eval ni HTML injecté.
   1. Juste avant l'envoi d'un formulaire sans HTMX, une petite requête (5 s au plus) vérifie que
      le serveur répond et que la session est ouverte (R25-12, R43-6, R42-6, R33-12 ; D-662) ;
      sinon la page reste, avec sa saisie, et une phrase dit quoi faire. La requête ne prolonge
      pas la session et n'écrit rien (accounts:session_state).
   2. Saisie gardée (R58-5, R10-3, R13-1, R01-16 ; D-662) : pendant la frappe, les textes et les
      choix d'un formulaire envoyé en POST sont gardés dans l'onglet (sessionStorage), sous
      l'adresse de la page et une marque opaque du compte ; ni fichier, ni mot de passe, ni code,
      ni champ caché, sauf les marques de ce qui était montré (D-039, D-661) et la signature
      (« data-kept »). Page rechargée, « ‹ », lien puis retour, session finie : la page les remet,
      les choix des sélecteurs compris, redemandés au serveur (R05-1),
      dit « Votre saisie a été gardée. » et propose « Effacer ». Effacée dès que le serveur a
      enregistré ; un autre compte ne voit rien ; plus de 12 heures (une heure après une fin de
      session) : effacée sans rien montrer. Page corrigée entre-temps par quelqu'un d'autre : seul
      revient ce que la personne a écrit et que personne d'autre n'a changé ; le reste montre ce qui
      est enregistré, et la page le dit. Session finie, avec ou sans HTMX : la page reste et
      « Se reconnecter » mène à la connexion, puis ramène à la page. */
(function () {
  "use strict";

  var script = document.currentScript;
  var STATE = script ? script.getAttribute("data-session-state") : "";
  var LOGIN = script ? script.getAttribute("data-login") || "" : "";
  var ACCOUNT = script ? script.getAttribute("data-account") || "" : "";
  var WAIT = 5000;
  var HOUR = 3600 * 1000;
  var MOVED = "moved"; // « sent » d'une saisie dont la réponse HTMX mène à une autre page
  var KEPT = "fildeau-saisie:";
  // Champs cachés gardés : ce qui était montré, pour qu'une correction faite entre-temps soit vue
  // à l'envoi (D-661), et la signature ; jamais un jeton, qui serait déjà servi. « base » : le compte
  // rendu montré (D-039) ; « shown » : le récapitulatif que le client a signé (D-193, D-850).
  var MARKS = /(^|-)(seen|version|base|shown|last_movement)$/;
  var LATEST = "Ouvrir la dernière version"; // le lien d'un refus (core/seen.py, D-665)
  var MESSAGES = {
    network: "Pas de réseau, ou réseau trop faible\u00a0: rien n'est envoyé. Votre saisie est gardée\u00a0: réessayez.",
    ended: "Votre session est finie. Votre saisie est gardée sur cet appareil.",
    kept: "Votre saisie a été gardée.",
    back: "Votre saisie a été gardée\u00a0: relisez-la, puis enregistrez.",
    changed: "Cette page a changé depuis que vous l'avez ouverte.", // comme core/seen.py
    dropped: "Ce que vous aviez écrit sans l'enregistrer n'est pas repris.",
    photos: "Les photos sont à reprendre.",
    files: "Les fichiers sont à reprendre."
  };
  var HTMX = "[hx-post],[hx-put],[hx-patch],[hx-delete],[hx-get],[data-hx-post],[hx-boost]";
  // Formulaire envoyé par son propre script (la conversation) : ni contrôle, ni saisie gardée
  // pendant la frappe ; gardée seulement quand la session finit.
  var OWN = "[data-own-send]";
  var ready = typeof WeakSet === "function" && typeof WeakMap === "function";
  var cleared = ready ? new WeakSet() : null;
  var ended = ready ? new WeakSet() : null;
  var dirty = ready ? new WeakSet() : null;
  var cancelled = ready ? new WeakSet() : null; // « Annuler » touché : la page suivante est en chemin
  var restored = ready ? new WeakSet() : null;
  var later = ready ? new WeakMap() : null;
  var sending = ready ? new WeakMap() : null;
  var requests = ready ? new WeakMap() : null;
  var waiting = [];
  var timer = null;

  function here() {
    return window.location.pathname + window.location.search;
  }

  function storage() {
    try {
      return window.sessionStorage;
    } catch (error) {
      return null;
    }
  }

  function read(box, key) {
    try {
      var value = JSON.parse(box.getItem(key) || "null");
      return value && typeof value === "object" && Array.isArray(value.fields) ? value : null;
    } catch (error) {
      return null;
    }
  }

  function write(box, key, value) {
    try {
      box.setItem(key, JSON.stringify(value));
    } catch (error) {
      // Stockage plein ou refusé : la saisie reste à l'écran.
    }
  }

  function posted(form) {
    return form instanceof HTMLFormElement && (form.getAttribute("method") || "").toLowerCase() === "post";
  }

  function formOf(node) {
    if (!node || !node.closest) {
      return null;
    }
    return node.form || node.closest("form");
  }

  function address(form) {
    return form.getAttribute("action") || form.getAttribute("hx-post") || "";
  }

  // Un formulaire se retrouve par sa page, son adresse d'envoi et son rang parmi ceux qui la partagent.
  function keyOf(form) {
    var target = address(form);
    var rank = Array.prototype.filter.call(document.forms, function (other) {
      return address(other) === target;
    }).indexOf(form);
    return KEPT + here() + "#" + target + "#" + rank;
  }

  // Gardé pendant la frappe : un formulaire envoyé en POST, sauf celui qu'un script envoie
  // lui-même et celui qui part à chaque changement.
  function draftable(form) {
    if (!ACCOUNT || !ready || !posted(form) || form.matches(OWN)) {
      return false;
    }
    return !/\b(change|input|keyup)\b/.test(form.getAttribute("hx-trigger") || "");
  }

  function kind(field) {
    return (field.type || "").toLowerCase();
  }

  function keepable(field) {
    var type = kind(field);
    if (!field.name || !/^(INPUT|SELECT|TEXTAREA)$/.test(field.tagName)) {
      return false;
    }
    if (/^(submit|button|reset|image|password|file)$/.test(type)) {
      return false;
    }
    if (/password|one-time-code/.test((field.getAttribute("autocomplete") || "").toLowerCase())) {
      return false;
    }
    return type !== "hidden" || MARKS.test(field.name) || field.hasAttribute("data-kept") || Boolean(chooser(field));
  }

  function collect(form) {
    var fields = [];
    var files = "";
    Array.prototype.forEach.call(form.elements, function (field) {
      if (kind(field) === "file") {
        Array.prototype.forEach.call(field.files || [], function (file) {
          files = /^image\//.test(file.type) ? "photos" : files || "files";
        });
        return;
      }
      if (!keepable(field)) {
        return;
      }
      var was = shown(field);
      if (choice(field)) {
        fields.push({ name: field.name, value: field.value, checked: field.checked, was: was });
      } else if (field.tagName === "SELECT" && field.multiple) {
        var values = [];
        Array.prototype.forEach.call(field.options, function (option) {
          if (option.selected) {
            values.push(option.value);
          }
        });
        fields.push({ name: field.name, values: values, was: was });
      } else {
        fields.push({ name: field.name, value: field.value, was: was });
      }
    });
    return { fields: fields, files: files };
  }

  function choice(field) {
    return /^(checkbox|radio)$/.test(kind(field));
  }

  // La saisie de ce champ parmi celles gardées : du même nom, dans l'ordre ; une case, sa valeur.
  function matching(field, items, used) {
    return next(items.filter(function (item) {
      return item.name === field.name && (!choice(field) || item.value === field.value);
    }), used);
  }

  // Une page refusée montre ce qui a été envoyé : ce qu'elle montrait avant vient de la saisie déjà
  // gardée.
  function inherit(form, items, old) {
    var mine = new Set();
    var theirs = new Set();
    Array.prototype.forEach.call(form.elements, function (field) {
      var item = keepable(field) ? matching(field, items, mine) : null;
      var first = item ? matching(field, old, theirs) : null;
      if (first) {
        item.was = first.was;
      }
    });
  }

  // « sent » : envoyé, en attente de la réponse ; « ended » : la session a fini ; « latest » : la
  // personne a touché « Ouvrir la dernière version ».
  function save(form, mark) {
    var box = storage();
    if (!box || !ACCOUNT || !posted(form)) {
      return "";
    }
    var key = keyOf(form);
    var old = read(box, key) || {};
    var taken = collect(form);
    var refused = refusedForm(form);
    if (refused && old.fields) {
      inherit(form, taken.fields, old.fields);
    }
    write(box, key, {
      account: ACCOUNT,
      at: Date.now(),
      fields: taken.fields,
      files: taken.files,
      ended: mark === "ended" || Boolean(old.ended),
      sent: mark === "sent" ? Date.now() : 0,
      refused: refused, // la page a déjà dit que rien n'est enregistré, et pourquoi
      latest: mark === "latest"
    });
    return key;
  }

  // Partie, sa réponse attendue, ou quittée par « Annuler » : une liste de propositions qui arrive à
  // ce moment ne la garde pas de nouveau, sinon la page rouverte remettrait ce qui vient d'être
  // enregistré ou abandonné.
  function gone(form) {
    if (cancelled.has(form)) {
      return true;
    }
    var box = storage();
    var entry = box ? read(box, keyOf(form)) : null;
    return Boolean(entry && entry.sent);
  }

  // Envoyé (ou effacé) : plus d'enregistrement en attente qui remettrait la saisie comme non envoyée.
  function forget(form) {
    waiting = waiting.filter(function (other) {
      return other !== form;
    });
  }

  function flush() {
    clearTimeout(timer);
    timer = null;
    var forms = waiting;
    waiting = [];
    forms.forEach(function (form) {
      if (form.isConnected) {
        save(form);
      }
    });
  }

  function remember(form) {
    if (!draftable(form)) {
      return;
    }
    dirty.add(form);
    if (waiting.indexOf(form) === -1) {
      waiting.push(form);
    }
    clearTimeout(timer);
    timer = setTimeout(flush, 400);
  }

  // Seule la saisie de la personne compte : une valeur remise par un script n'écrase pas la saisie
  // gardée avant que tout soit revenu ; et la personne qui reprend la main arrête la reprise.
  function edited(form, event) {
    if (!form || event.isTrusted === false) {
      return;
    }
    if (later) {
      later.delete(form);
      cancelled.delete(form);
    }
    remember(form);
  }

  ["input", "change"].forEach(function (type) {
    document.addEventListener(type, function (event) {
      edited(formOf(event.target), event);
    }, true);
  });
  // La signature au doigt : son champ caché change à la fin du trait ou par « Effacer la signature ».
  ["pointerup", "click"].forEach(function (type) {
    document.addEventListener(type, function (event) {
      var pad = event.target && event.target.closest ? event.target.closest("[data-signature]") : null;
      if (pad) {
        edited(formOf(pad), event);
      }
    }, true);
  });
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "hidden") {
      flush();
    }
  });
  window.addEventListener("pagehide", flush);

  var REFUSED = '[aria-invalid="true"], .errorlist li, div.errors[role="alert"]';

  function refusedForm(form) {
    return Boolean(form.querySelector(REFUSED));
  }

  function marks(form) {
    return Array.prototype.filter.call(form.elements, function (field) {
      return kind(field) === "hidden" && MARKS.test(field.name) && field.value !== "";
    });
  }

  // La page a été corrigée depuis cette saisie. Remise avec sa marque d'avant, elle serait refusée à
  // chaque envoi ; entière et sans elle, elle effacerait la correction de quelqu'un d'autre sans un
  // mot (D-661).
  function outdated(form, items) {
    return marks(form).some(function (field) {
      var kept = items.filter(function (item) {
        return item.name === field.name;
      });
      return kept.length > 0 && !kept.some(function (item) {
        return item.value === field.value;
      });
    });
  }

  function said(item) {
    return "checked" in item ? item.checked : item.values ? item.values.join("\n") : item.value;
  }

  function typed(item) {
    return "was" in item && said(item) !== item.was;
  }

  // D'une saisie faite sur une page corrigée depuis : ce que la personne a écrit, là où personne
  // d'autre n'a rien changé. Le reste (« skip ») laisse voir ce qui est enregistré.
  function merged(form, items) {
    var used = new Set();
    var changed = {};
    Array.prototype.forEach.call(form.elements, function (field) {
      var item = keepable(field) ? matching(field, items, used) : null;
      if (item && item.was !== shown(field)) {
        changed[field.name] = true;
      }
    });
    return items.map(function (item) {
      return typed(item) && !changed[item.name] ? item : { name: item.name, value: item.value, skip: true };
    });
  }

  // L'heure du moment (« data-now ») que la personne n'a pas touchée reste celle de l'horloge, jamais
  // celle de l'ouverture d'avant ; écrite par elle, elle revient toujours (D-850).
  function clocked(form, kept, items) {
    return items.map(function (item, index) {
      var proposed = Array.prototype.some.call(form.elements, function (field) {
        return field.name === item.name && field.hasAttribute("data-now");
      });
      if (!proposed) {
        return item;
      }
      return typed(kept[index]) ? kept[index] : { name: item.name, value: item.value, skip: true };
    });
  }

  // Au « Retour » du navigateur, il remet lui-même, et après nous, tout ce qui était écrit : un champ
  // passé reprend ce qui est enregistré, sauf si la personne écrit déjà.
  function afterBrowser(form, kept, items) {
    if (document.readyState === "complete") {
      return;
    }
    window.addEventListener("pageshow", function () {
      var used = new Set();
      var back = [];
      Array.prototype.forEach.call(later.has(form) ? form.elements : [], function (field) {
        var item = keepable(field) && kind(field) !== "hidden" ? matching(field, kept, used) : null;
        if (!item || !items[kept.indexOf(item)].skip) {
          return;
        }
        var server = served(field);
        if (said(item) === shown(field) || said(item) !== current(field)) {
          return;
        }
        if (choice(field)) {
          back.push({ field: field, checked: server });
        } else if (field.tagName === "SELECT") {
          back.push({ field: field, values: server });
        } else {
          back.push({ field: field, value: server });
        }
      });
      revert(form, back);
    }, { once: true });
  }

  // Ce que le serveur a donné (le navigateur peut avoir déjà remis la saisie au rechargement).
  function served(field) {
    var type = kind(field);
    if (type === "checkbox" || type === "radio") {
      return field.defaultChecked;
    }
    if (field.tagName === "SELECT") {
      var shown = Array.prototype.filter.call(field.options, function (option) {
        return option.defaultSelected;
      });
      if (!shown.length && !field.multiple && field.options.length) {
        shown = [field.options[0]];
      }
      return shown.map(function (option) {
        return option.value;
      });
    }
    return type === "hidden" ? field.value : field.defaultValue;
  }

  function shown(field) {
    var server = served(field);
    return Array.isArray(server) ? server.join("\n") : server;
  }

  function current(field) {
    if (field.tagName !== "SELECT") {
      return choice(field) ? field.checked : field.value;
    }
    return Array.prototype.filter.call(field.options, function (option) {
      return option.selected;
    }).map(function (option) {
      return option.value;
    }).join("\n");
  }

  function pick(field, values) {
    Array.prototype.forEach.call(field.options, function (option) {
      option.selected = values.indexOf(option.value) !== -1;
    });
  }

  // Le choix d'un sélecteur (immeuble, lieu, demandeur, contact) revient par le serveur, comme quand
  // on le choisit : la page montre l'élément choisi, pas seulement son identifiant (R05-1).
  function chooser(field) {
    var box = field.parentElement;
    if (kind(field) !== "hidden" || !/_id$/.test(field.name) || !box || !box.id) {
      return null;
    }
    return box.hasAttribute("data-kept-choose") ? box : null;
  }

  function next(items, used) {
    for (var index = 0; index < items.length; index += 1) {
      if (!used.has(items[index])) {
        used.add(items[index]);
        return items[index];
      }
    }
    return null;
  }

  // Remet la saisie gardée dans ces champs ; note, pour « Effacer », ce que le serveur avait donné,
  // et les choix à redemander au serveur.
  function apply(fields, items, used, undo, loads) {
    var queue = {};
    items.forEach(function (item) {
      if (!used.has(item)) {
        (queue[item.name] = queue[item.name] || []).push(item);
      }
    });
    Array.prototype.forEach.call(fields, function (field) {
      if (!keepable(field) || !queue[field.name]) {
        return;
      }
      var type = kind(field);
      var box = chooser(field);
      if (box) {
        var chosen = next(queue[field.name], used);
        if (chosen && !chosen.skip && typeof chosen.value === "string" && chosen.value !== field.value) {
          loads.push({ id: box.id, name: field.name, value: chosen.value });
          undo.push({ picker: box.id, name: field.name, value: field.value });
        }
        return;
      }
      var server = served(field);
      if (type === "checkbox" || type === "radio") {
        var match = queue[field.name].filter(function (item) {
          return !used.has(item) && item.value === field.value;
        })[0];
        if (match) {
          used.add(match);
          if (!match.skip && Boolean(match.checked) !== server) {
            undo.push({ field: field, checked: server });
            field.checked = Boolean(match.checked);
          }
        }
        return;
      }
      var item = next(queue[field.name], used);
      if (!item || item.skip) {
        return;
      }
      if (field.tagName === "SELECT") {
        var values = item.values || [item.value];
        var known = !values.length || Array.prototype.some.call(field.options, function (option) {
          return values.indexOf(option.value) !== -1;
        });
        if (known && values.join("\n") !== server.join("\n")) {
          undo.push({ field: field, values: server });
          pick(field, values);
        }
      } else if (typeof item.value === "string" && item.value !== server) {
        undo.push({ field: field, value: server });
        field.value = item.value;
      }
    });
  }

  function changed(changes) {
    changes.forEach(function (change) {
      if (change.field && change.field.isConnected) {
        change.field.dispatchEvent(new Event("change", { bubbles: true }));
      }
    });
  }

  // HTMX prêt (son premier « htmx:load ») : les choix peuvent être redemandés au serveur.
  var htmxReady = false;
  var onReady = [];

  function whenHtmx(task) {
    if (htmxReady) {
      task();
    } else {
      onReady.push(task);
    }
  }

  function fetchChoice(load) {
    var box = document.getElementById(load.id);
    var field = box ? Array.prototype.filter.call(box.children, function (child) {
      return child.tagName === "INPUT" && child.name === load.name;
    })[0] : null;
    var url = box ? box.getAttribute("data-kept-choose") : "";
    if (!window.htmx || !field || !url || field.value === load.value) {
      return Promise.resolve();
    }
    var target = { target: box, swap: "outerHTML" };
    return Promise.resolve(window.htmx.ajax("GET", url + encodeURIComponent(load.value), target)).catch(function () {
      // Pas de réseau : le sélecteur reste tel que le serveur l'a donné.
    });
  }

  // Un choix après l'autre, dans l'ordre de la page : le lieu dépend de l'immeuble, le contact du lieu.
  function fetchAll(loads) {
    return loads.reduce(function (chain, load) {
      return chain.then(function () {
        return fetchChoice(load);
      });
    }, Promise.resolve());
  }

  function locate(form, change) {
    var old = change.field;
    return Array.prototype.filter.call(form.elements, function (field) {
      return field.name === old.name && (!("checked" in change) || field.value === old.value);
    })[0] || null;
  }

  function revert(form, undo) {
    var loads = [];
    var back = [];
    undo.forEach(function (change) {
      if (change.picker) {
        loads.push({ id: change.picker, name: change.name, value: change.value });
        return;
      }
      var field = change.field.isConnected ? change.field : locate(form, change);
      if (!field) {
        return;
      }
      if ("checked" in change) {
        field.checked = change.checked;
      } else if (change.values) {
        pick(field, change.values);
      } else {
        field.value = change.value;
      }
      back.push({ field: field });
    });
    changed(back);
    whenHtmx(function () {
      fetchAll(loads);
    });
  }

  function tell(form, text) {
    var told = document.createElement("p");
    told.className = "notice send-kept";
    told.setAttribute("role", "status");
    told.textContent = text;
    form.insertBefore(told, form.firstChild);
    return told;
  }

  function notice(form, key, entry, undo, text) {
    var told = tell(form, text + (entry.files ? " " + MESSAGES[entry.files] : "") + " ");
    var wipe = document.createElement("button");
    wipe.type = "button";
    wipe.className = "button secondary";
    wipe.textContent = "Effacer";
    wipe.addEventListener("click", function () {
      later.delete(form);
      revert(form, undo);
      var signed = undo.some(function (change) {
        return change.field && change.field.hasAttribute("data-kept");
      });
      var clear = form.querySelector("[data-signature-clear]");
      if (signed && clear) {
        clear.click();
      }
      var box = storage();
      if (box) {
        box.removeItem(key);
      }
      dirty.delete(form);
      forget(form);
      told.parentNode.removeChild(told);
    });
    told.appendChild(wipe);
  }

  function restore(root) {
    var box = storage();
    if (!box || !ACCOUNT || !ready || !root || !root.querySelectorAll) {
      return;
    }
    var forms = root.tagName === "FORM" ? [root] : Array.prototype.slice.call(root.querySelectorAll("form"));
    forms.forEach(function (form) {
      if (!posted(form) || restored.has(form)) {
        return;
      }
      restored.add(form);
      var key = keyOf(form);
      var entry = read(box, key);
      if (!entry || entry.sent) {
        return;
      }
      if (refusedForm(form)) {
        // Revenu refusé : la page montre ce qui a été envoyé ; c'est la saisie gardée.
        save(form);
        return;
      }
      var items = entry.fields;
      var newer = entry.latest || outdated(form, items);
      var lost = false; // écrit par la personne, changé aussi par quelqu'un d'autre
      if (newer) {
        items = merged(form, items);
      }
      items = clocked(form, entry.fields, items);
      if (newer) {
        lost = !entry.refused && entry.fields.some(function (item, index) {
          return typed(item) && items[index].skip;
        });
      }
      var used = new Set();
      var undo = [];
      var loads = [];
      apply(form.elements, items, used, undo, loads);
      if (newer) {
        later.set(form, { items: items, used: used, undo: undo });
        afterBrowser(form, entry.fields, items);
      }
      if (!undo.length && !loads.length && !entry.files) {
        box.removeItem(key);
        if (lost) {
          tell(form, MESSAGES.changed + " " + MESSAGES.dropped);
        }
        return;
      }
      var text = entry.ended || newer ? MESSAGES.back : MESSAGES.kept;
      notice(form, key, entry, undo, lost ? MESSAGES.changed + " " + text : text);
      if (form.matches(OWN)) {
        box.removeItem(key);
      } else {
        dirty.add(form);
        if (newer) {
          box.removeItem(key);
          save(form); // avec la marque de la page
        } else {
          entry.ended = false;
          entry.at = Date.now();
          write(box, key, entry);
        }
        // Ce qui n'est pas encore sur la page (le lieu, après son immeuble) revient quand il arrive.
        later.set(form, { items: items, used: used, undo: undo });
      }
      // Après HTMX : une date remise recharge aussi la journée des intervenants (« change from »).
      whenHtmx(function () {
        changed(undo);
        fetchAll(loads);
      });
    });
  }

  // Contenu arrivé après coup dans un formulaire en cours de reprise : sa part de saisie revient.
  function resume(root) {
    var form = root.closest("form");
    var state = form ? later.get(form) : null;
    if (!state) {
      return;
    }
    var fields = /^(INPUT|SELECT|TEXTAREA)$/.test(root.tagName) ? [root] : root.querySelectorAll("input, select, textarea");
    var count = state.undo.length;
    var loads = [];
    apply(fields, state.items, state.used, state.undo, loads);
    changed(state.undo.slice(count));
    fetchAll(loads);
  }

  // Un autre compte, ou trop ancienne : effacée sans rien montrer.
  function purge(box) {
    var now = Date.now();
    for (var index = box.length - 1; index >= 0; index -= 1) {
      var key = box.key(index);
      if (key && key.indexOf(KEPT) === 0) {
        var old = read(box, key);
        var limit = old && old.ended ? HOUR : 12 * HOUR;
        if (!old || old.account !== ACCOUNT || !(now - old.at >= 0 && now - old.at <= limit)) {
          box.removeItem(key);
        }
      }
    }
  }

  // Après un envoi, la page suivante dit si le serveur a enregistré : message de réussite, ou
  // redirection sans message d'erreur, la saisie s'efface ; sinon elle reste gardée. Une redirection
  // peut aussi refuser (chantier fermé entre-temps, double authentification à activer, D-912).
  function settle(box) {
    var refused = Array.prototype.some.call(document.forms, refusedForm);
    var timing = window.performance || null;
    var visits = timing && timing.getEntriesByType ? timing.getEntriesByType("navigation") : [];
    var moved = visits.length ? visits[0].redirectCount > 0 : Boolean(timing && timing.navigation && timing.navigation.redirectCount);
    var done = Boolean(document.querySelector("ul.messages li.success"));
    var error = Boolean(document.querySelector("ul.messages :is(li.error, li.not-saved)"));
    for (var index = box.length - 1; index >= 0; index -= 1) {
      var key = box.key(index);
      var entry = key && key.indexOf(KEPT) === 0 ? read(box, key) : null;
      if (!entry || !entry.sent) {
        continue;
      }
      if (!refused && (done || (!error && (moved || entry.sent === MOVED)))) {
        box.removeItem(key);
      } else {
        entry.sent = 0;
        entry.refused = true;
        write(box, key, entry);
      }
    }
  }

  function start() {
    var box = storage();
    if (!box || !ACCOUNT) {
      return;
    }
    purge(box);
    settle(box);
    restore(document);
  }

  // Envoi sans HTMX qui part vraiment (après le contrôle) : la saisie attend la réponse.
  window.addEventListener("submit", function (event) {
    var form = event.target;
    if (event.defaultPrevented || !draftable(form) || form.closest(HTMX)) {
      return;
    }
    var box = storage();
    if (dirty.has(form) || (box && read(box, keyOf(form)))) {
      forget(form);
      save(form, "sent");
    }
  });

  // « Se reconnecter » : la saisie est gardée de nouveau (elle a pu changer), puis la connexion.
  function offer(form, element) {
    save(form, "ended");
    if (!LOGIN || element.querySelector("[data-reconnect]")) {
      return;
    }
    var button = document.createElement("button");
    button.type = "button";
    button.className = "button secondary";
    button.setAttribute("data-reconnect", "");
    button.textContent = "Se reconnecter";
    button.addEventListener("click", function () {
      save(form, "ended");
      window.location.assign(LOGIN + "?next=" + encodeURIComponent(here()));
    });
    element.appendChild(document.createTextNode(" "));
    element.appendChild(button);
  }

  function watched(form) {
    if (!STATE || !cleared || !window.fetch || !posted(form) || form.matches(OWN)) {
      return false;
    }
    return !form.closest(HTMX);
  }

  // « ouvert » : la page envoie ; « session finie » ou pas de réponse : elle reste. Toute autre
  // réponse du serveur (une redirection, un refus) le laisse décider, comme sans script.
  function check() {
    var controller = typeof AbortController === "function" ? new AbortController() : null;
    var timeout = setTimeout(function () {
      if (controller) {
        controller.abort();
      }
    }, WAIT);
    return fetch(STATE, {
      credentials: "same-origin",
      cache: "no-store",
      redirect: "manual",
      headers: { Accept: "text/plain" },
      signal: controller ? controller.signal : undefined
    }).then(function (response) {
      if (response.status >= 500) {
        return "network";
      }
      if (response.type === "opaqueredirect" || !response.ok) {
        return "open";
      }
      return response.text().then(function (text) {
        return text.trim() === "session finie" ? "ended" : "open";
      });
    }).catch(function () {
      return "network";
    }).then(function (state) {
      clearTimeout(timeout);
      return state;
    });
  }

  // La phrase au-dessus des boutons du formulaire, annoncée au lecteur d'écran.
  function note(form, submitter) {
    var element = form.querySelector(".send-check");
    if (!element) {
      element = document.createElement("p");
      element.className = "errors send-check";
      element.setAttribute("role", "alert");
      var anchor = submitter ? submitter.closest(".actions") || submitter : form.querySelector(".actions");
      if (anchor && form.contains(anchor)) {
        anchor.parentNode.insertBefore(element, anchor);
      } else {
        form.appendChild(element);
      }
    }
    return element;
  }

  /* Un seul message à la fois (liste C2, R10-10) : « Pas de réseau » ou un refus fait partir la
     confirmation d'avant, une réponse enregistrée l'erreur d'avant. */
  function dropConfirmations() {
    document.querySelectorAll("ul.messages li.message.success, ul.messages li.message.info").forEach(function (item) {
      var list = item.parentNode;
      list.removeChild(item);
      if (!list.querySelector("li")) {
        var holder = list.parentNode && list.parentNode.getAttribute("role") === "status" ? list.parentNode : list;
        holder.parentNode.removeChild(holder);
      }
    });
  }

  function say(form, submitter, state) {
    dropConfirmations();
    var shown = note(form, submitter);
    shown.textContent = MESSAGES[state];
    if (state === "ended") {
      offer(form, shown);
    }
    shown.scrollIntoView({ block: "nearest" });
  }

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!watched(form)) {
      return;
    }
    if (cleared.has(form)) {
      cleared.delete(form);
      return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
    if (form.hasAttribute("data-send-checking")) {
      return;
    }
    form.setAttribute("data-send-checking", "");
    var submitter = event.submitter && event.submitter.form === form ? event.submitter : null;
    check().then(function (state) {
      form.removeAttribute("data-send-checking");
      var shown = form.querySelector(".send-check");
      if (state === "open") {
        if (shown) {
          shown.parentNode.removeChild(shown);
        }
        if (typeof form.requestSubmit === "function") {
          cleared.add(form);
          form.requestSubmit(submitter);
        } else {
          form.submit();
        }
        return;
      }
      say(form, submitter, state);
    });
  }, true);

  function toLogin(target) {
    if (!target || !LOGIN) {
      return false;
    }
    try {
      return new URL(target, window.location.href).pathname === new URL(LOGIN, window.location.href).pathname;
    } catch (error) {
      return false;
    }
  }

  function verbOf(detail) {
    return detail.requestConfig ? String(detail.requestConfig.verb || "").toLowerCase() : "";
  }

  function requestForm(detail) {
    var source = detail.elt;
    if (!source) {
      return null;
    }
    return source.tagName === "FORM" ? source : formOf(source);
  }

  // Avec HTMX (le compte rendu d'abord) : la saisie attend la réponse du serveur.
  document.addEventListener("htmx:beforeRequest", function (event) {
    var detail = event.detail || {};
    var verb = verbOf(detail);
    var form = requestForm(detail);
    if (!form || !verb || verb === "get" || !draftable(form)) {
      return;
    }
    ended.delete(form);
    var box = storage();
    if (dirty.has(form) || (box && read(box, keyOf(form)))) {
      forget(form);
      sending.set(form, save(form, "sent"));
      if (detail.xhr) {
        requests.set(detail.xhr, form);
      }
    }
  });

  // Un envoi qui revient sur la page de connexion ne la met pas à la place du formulaire : la page
  // reste, avec sa saisie.
  document.addEventListener("htmx:beforeOnLoad", function (event) {
    var detail = event.detail || {};
    var xhr = detail.xhr;
    var verb = verbOf(detail);
    if (!xhr || !verb || verb === "get") {
      return;
    }
    if (!toLogin(xhr.getResponseHeader("HX-Redirect")) && !toLogin(xhr.responseURL)) {
      return;
    }
    event.preventDefault();
    var form = requestForm(detail);
    if (form) {
      if (ended) {
        ended.add(form);
      }
      say(form, null, "ended");
    } else if (LOGIN) {
      // Un bouton seul (rien de saisi) : la connexion, puis retour à la page.
      window.location.assign(LOGIN + "?next=" + encodeURIComponent(here()));
    }
  });

  // Réponse arrivée : enregistrée (sans le formulaire refusé), la saisie s'efface ; refusée ou
  // sans réponse, elle reste gardée.
  document.addEventListener("htmx:afterRequest", function (event) {
    var detail = event.detail || {};
    var form = requestForm(detail);
    // Réponse qui remplace le formulaire (page « boostée ») : HTMX signale la fin sur la page.
    if (sending && (!form || !sending.has(form)) && detail.xhr) {
      form = requests.get(detail.xhr) || form;
    }
    var key = form && sending ? sending.get(form) : "";
    if (!key) {
      return;
    }
    sending.delete(form);
    var box = storage();
    var entry = box ? read(box, key) : null;
    if (!entry || ended.has(form)) {
      return;
    }
    var again = form.isConnected ? form : null;
    Array.prototype.forEach.call(document.forms, function (other) {
      if (!again && keyOf(other) === key) {
        again = other;
      }
    });
    // Une réponse « HX-Redirect » (enregistré, page suivante) n'a pas de `successful` : le code
    // de la réponse fait foi ; une requête coupée (code 0) garde la saisie.
    var status = detail.xhr ? detail.xhr.status : 0;
    var passed = status ? status < 400 : Boolean(detail.successful);
    if (!passed || (again && refusedForm(again))) {
      entry.sent = 0;
      write(box, key, entry);
      return;
    }
    dirty.delete(form);
    if (detail.xhr && detail.xhr.getResponseHeader("HX-Redirect")) {
      entry.sent = MOVED; // enregistré ou refusé : la page suivante le dit (« settle »)
      write(box, key, entry);
      return;
    }
    box.removeItem(key);
  });

  // « Annuler » dans un formulaire : la personne renonce, sa saisie gardée part avec elle. « Ouvrir la
  // dernière version », après le refus d'une page corrigée entre-temps (D-661) : la page rouverte
  // montre ce qui est enregistré, avec ce que personne d'autre n'a changé de sa saisie.
  document.addEventListener("click", function (event) {
    var control = event.target && event.target.closest ? event.target.closest("a, button") : null;
    var form = control ? formOf(control) : null;
    if (!form || !draftable(form) || (control.tagName === "BUTTON" && control.type !== "button")) {
      return;
    }
    var words = control.textContent.trim();
    var reopened = words === LATEST && refusedForm(form) && marks(form).length > 0;
    if (!control.hasAttribute("data-cancel") && words !== "Annuler" && !reopened) {
      cancelled.delete(form); // la page est restée : la personne continue
      return;
    }
    forget(form);
    dirty.delete(form);
    cancelled.add(form);
    if (reopened) {
      save(form, "latest");
      return;
    }
    var box = storage();
    if (box) {
      box.removeItem(keyOf(form));
    }
  });

  // Un script qui envoie lui-même (la conversation) signale une session finie sur son formulaire.
  document.addEventListener("fildeau:session-ended", function (event) {
    var form = formOf(event.target);
    if (form) {
      event.preventDefault();
      say(form, null, "ended");
    }
  });

  // Contenu apporté par HTMX : un formulaire (page « boostée ») retrouve sa saisie, la part d'un
  // formulaire en cours de reprise aussi ; un choix fait dans un sélecteur est gardé.
  document.addEventListener("htmx:load", function (event) {
    var elt = event.detail && event.detail.elt ? event.detail.elt : event.target;
    if (!htmxReady) {
      htmxReady = true;
      onReady.splice(0).forEach(function (task) {
        task();
      });
    }
    if (!ready || !elt || !elt.closest) {
      return;
    }
    restore(elt);
    resume(elt);
    var form = elt.closest("form");
    if (form && restored.has(form) && !gone(form)) {
      remember(form);
    }
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
