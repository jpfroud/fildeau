/* Conversation d'un groupe (spec 012, D-236) : envoi sans rechargement, rafraîchissement
   toutes les 15 s tant que la page est visible (et aussitôt quand elle le redevient),
   « Messages précédents », retraits et présence. Sans ce script, la page marche avec ses
   formulaires et ses liens.

   - Le HTML inséré vient seulement des gabarits de Fildeau (réponses JSON de la même origine),
     lu dans un <template> (inerte) ; aucun style en ligne (CSP).
   - fetch avec redirect « manual » : une session terminée arrête le rafraîchissement et le dit,
     sans jamais afficher la page de connexion dans la conversation (comme la cloche, F2).
   - La requête de rafraîchissement est passive : elle ne prolonge pas la session.
   - « actif=1 » si la page est visible et utilisée (touche, clic, toucher ou défilement dans
     les 2 dernières minutes) : le serveur marque alors lu et note la présence (research.md R3).
   - L'envoi part sur l'évènement « submit » du formulaire (jamais le clic), et seulement s'il
     n'a pas été arrêté avant : la garde de core/field.js retient l'envoi pendant la
     préparation des photos ; le FormData est construit au moment de l'envoi.
   - À l'ouverture, on arrive au premier message non lu, sous la ligne « Nouveaux messages »
     (R40-2, D-706) ; de même au retour sur une page restée ouverte, cachée entre-temps (téléphone
     verrouillé). Page visible : les messages arrivent en bas, comme avant.
   - Un envoi abouti ne vide que ce qui est parti : le texte écrit ou les fichiers choisis
     pendant l'envoi restent (revue GStack).
   - Chaque fichier choisi se voit avant l'envoi, avec sa croix (R53-3, D-703) ; l'aperçu d'une
     photo est une petite image « data: », la CSP n'admet pas « blob: ».
   - Au téléphone, pendant qu'on écrit, le champ prend la place des onglets, sur le clavier
     (R53-5, D-709), et le dernier message reste au-dessus de lui.
   - Les tailles sont contrôlées avant l'envoi, avec les limites et les messages que le serveur
     a mis dans le champ des fichiers ; « Envoi en cours… » jusqu'à la réponse (lot L7, D-516).
   - Pouce (lot L7, D-517) : un échec ne ferme jamais la conversation ; le rafraîchissement met
     les pouces à jour, sauf pour un message touché par un appui plus récent que lui.
   - Notifications du groupe (R53-2, D-702) : coupées ou rétablies sans recharger la page, qui
     redescendait au dernier message ; le bouton change et une phrase le dit, là où l'on est. */
(function () {
  "use strict";

  var PERIOD = 15000;
  var IN_USE = 120000;
  var LATEST = "Ouvrir la dernière version";
  // Session finie : le message en cours d'écriture est gardé, « Se reconnecter » le remet après
  // la connexion (core/send_check.js ; liste C2, R58-5, D-662).
  var SESSION_ENDED = "Votre session est finie.";
  var GONE = "Vous ne faites plus partie de ce groupe.";
  var FAILED = "L'envoi n'a pas abouti. Votre message est gardé : réessayez.";
  var ARCHIVED = "Ce groupe est archivé : on ne peut plus y écrire.";
  var EMPTY = "Écrivez un message ou joignez un fichier.";
  var KEPT = "Votre message n'est pas parti : le voici, pour le copier.";
  var THUMB_FAILED = "Le pouce n'a pas abouti : réessayez.";
  var MUTE_FAILED = "Le changement n'a pas abouti : réessayez.";
  var PREVIEW = 228;  // côté de l'aperçu d'une photo choisie : 76 px à l'écran, trois fois plus fin
  var NAME_END = 8;  // fin d'un nom de fichier toujours lisible (comme file_name, templatetags/chat.py)

  var root = document.querySelector("[data-chat]");
  if (!root || !window.fetch || !("content" in document.createElement("template"))) {
    return;
  }
  var list = root.querySelector("[data-messages]");
  var status = root.querySelector("[data-chat-status]");
  var compose = root.querySelector("[data-compose]");
  var last = Number(root.getAttribute("data-last")) || 0;
  var oldest = Number(root.getAttribute("data-oldest")) || 0;
  var read = Number(root.getAttribute("data-read")) || 0;  // lu avant l'ouverture (ligne affichée)
  var returning = false;  // page cachée depuis le dernier rafraîchissement
  var lastUse = Date.now();
  var timer = null;
  var polling = false;
  var again = false;
  var stopped = false;
  var sending = false;
  /* Appuis sur le pouce numérotés : un rafraîchissement parti avant le dernier appui sur un
     message ne change pas ce message (revue R9, D-517). */
  var taps = 0;
  var lastTap = {};

  function token() {
    var field = root.querySelector("input[name=csrfmiddlewaretoken]");
    return field ? field.value : "";
  }

  function say(text) {
    if (!status) {
      return;
    }
    status.textContent = "";
    window.setTimeout(function () { status.textContent = text; }, 50);
  }

  function nearEnd() {
    var page = document.documentElement;
    return page.scrollHeight - (window.scrollY + window.innerHeight) < 160;
  }

  function toEnd() {
    window.scrollTo(0, document.documentElement.scrollHeight);
  }

  // I-7 : à l'ouverture, descendre seulement si le dernier message est caché (sous le champ
  // d'écriture ou sous le bas de l'écran) ; une conversation courte garde son en-tête à l'écran.
  function newestHidden() {
    var newest = list ? list.lastElementChild : null;
    if (!newest) {
      return false;
    }
    var limit = compose ? compose.getBoundingClientRect().top : window.innerHeight;
    return newest.getBoundingClientRect().bottom > limit + 1;
  }

  /* « Nouveaux messages » devant le premier message d'une autre personne arrivé après ``read``, son
     séparateur de jour compris. */
  function placeNew(line) {
    var found = Array.prototype.find.call(list.querySelectorAll("li.chat-msg[data-id]"), function (item) {
      return Number(item.getAttribute("data-id")) > read && !item.classList.contains("chat-msg--mine") &&
        !item.classList.contains("chat-msg--retracted");
    });
    if (!found) {
      return;
    }
    var before = found.previousElementSibling;
    list.insertBefore(line, before && before.hasAttribute("data-day") ? before : found);
  }

  /* Arrivée dans la conversation : au premier message non lu, sous sa ligne ; tout lu, au dernier
     message. Rien ne bouge si tout est à l'écran, ni si la ligne est déjà dans sa moitié haute
     (l'en-tête du groupe reste alors visible au téléphone). */
  function arrive() {
    if (!newestHidden()) {
      return;
    }
    var line = list.querySelector("[data-new]");
    if (!line) {
      toEnd();
    } else if (line.getBoundingClientRect().top > window.innerHeight / 2) {
      line.scrollIntoView({block: "start"});
    }
  }

  /* Un changement au-dessus des messages : au bureau, l'en-tête reste en haut et l'on lit plus
     bas ; ce qu'on lit ne bouge pas à l'écran. */
  function inPlace(change) {
    var head = root.querySelector(".chat-head");
    var before = list.getBoundingClientRect().top;
    var below = head && before < head.getBoundingClientRect().bottom;
    change();
    var moved = list.getBoundingClientRect().top - before;
    if (below && moved) {
      window.scrollTo(0, window.scrollY + moved);
    }
  }

  function request(url, options) {
    var settings = options || {};
    settings.credentials = "same-origin";
    settings.redirect = "manual";
    settings.cache = "no-store";
    settings.headers = {"Accept": "application/json", "X-CSRFToken": token()};
    return window.fetch(url, settings).then(function (response) {
      if (response.type === "opaqueredirect" || response.status === 0) {
        // Le texte en cours est gardé avant que le champ se ferme ; la phrase et « Se reconnecter »
        // se posent dans le formulaire (core/send_check.js).
        if (!stopped) {
          var handled = Boolean(compose) && !compose.dispatchEvent(
            new CustomEvent("fildeau:session-ended", { bubbles: true, cancelable: true })
          );
          stop(handled ? "" : SESSION_ENDED);
        }
        return null;
      }
      if (response.status === 403) {
        stop(GONE);
        return null;
      }
      return response.json().then(function (body) {
        return {ok: response.ok, status: response.status, body: body || {}};
      }, function () {
        return {ok: false, status: response.status, body: {}};
      });
    });
  }

  /* Messages rendus par le serveur → nœuds, sans ceux déjà affichés (et sans leur séparateur). */
  function nodes(html) {
    var template = document.createElement("template");
    template.innerHTML = html || "";
    var items = Array.prototype.slice.call(template.content.children);
    var kept = [];
    items.forEach(function (item, index) {
      var id = item.getAttribute("data-id");
      if (id && list.querySelector('li[data-id="' + id + '"]')) {
        if (kept.length && kept[kept.length - 1].hasAttribute("data-day") && items[index - 1] === kept[kept.length - 1]) {
          kept.pop();
        }
        return;
      }
      kept.push(item);
    });
    return kept;
  }

  function element(tag, name, text) {
    var node = document.createElement(tag);
    if (name) {
      node.className = name;
    }
    if (text) {
      node.textContent = text;
    }
    return node;
  }

  function dateOf(item) {
    return item ? item.getAttribute("data-date") : null;
  }

  function lastMessage() {
    var found = list.querySelectorAll("li[data-id]");
    return found.length ? found[found.length - 1] : null;
  }

  /* Nouveaux messages en bas ; un séparateur de jour déjà présent n'est pas répété. ``back`` : la
     page revient à l'écran, ils prennent la ligne « Nouveaux messages ». */
  function add(html, newLast, back) {
    var kept = nodes(html);
    var seen = last;
    if (typeof newLast === "number" && newLast > last) {
      last = newLast;
    }
    if (!kept.length) {
      return 0;
    }
    var follow = nearEnd();
    var previous = lastMessage();
    if (kept[0].hasAttribute("data-day") && previous && dateOf(previous) === kept[0].getAttribute("data-day")) {
      kept.shift();
    }
    var others = 0;
    kept.forEach(function (item) {
      if (item.classList.contains("chat-msg") && !item.classList.contains("chat-msg--mine")) {
        others += 1;
      }
      list.appendChild(item);
    });
    if (back && others) {
      read = seen;
      var line = list.querySelector("[data-new]") || element("li", "chat-new");
      if (!line.firstChild) {
        line.setAttribute("data-new", "");
        line.appendChild(element("span", "", "Nouveaux messages"));
      }
      placeNew(line);
    }
    if (follow && back && others) {
      arrive();
    } else if (follow) {
      toEnd();
    }
    if (others) {
      say(others === 1 ? "1 nouveau message" : others + " nouveaux messages");
    }
    return others;
  }

  /* Messages précédents en haut, à la même place à l'écran ; séparateur en double retiré à la
     jonction (revue R9). */
  function prepend(html) {
    var kept = nodes(html);
    if (!kept.length) {
      return;
    }
    var page = document.documentElement;
    var height = page.scrollHeight;
    var top = window.scrollY;
    var line = list.querySelector("[data-new]");
    if (line) {
      line.remove();
    }
    var first = list.firstElementChild;
    var lastAdded = null;
    kept.forEach(function (item) {
      list.insertBefore(item, first);
      if (item.hasAttribute("data-id")) {
        lastAdded = item;
      }
    });
    if (first && first.hasAttribute("data-day") && lastAdded && dateOf(lastAdded) === first.getAttribute("data-day")) {
      first.remove();
    }
    if (line) {
      placeNew(line);  // plus de 50 non-lus : elle remonte avec les précédents
    }
    window.scrollTo(0, top + page.scrollHeight - height);
  }

  function retract(id) {
    var item = list.querySelector('li.chat-msg[data-id="' + id + '"]');
    if (!item || item.classList.contains("chat-msg--retracted")) {
      return;
    }
    item.classList.add("chat-msg--retracted");
    var bubble = item.querySelector(".chat-bubble");
    if (!bubble) {
      return;
    }
    bubble.querySelectorAll(".chat-text, .chat-files, .chat-thumbs, .chat-actions").forEach(function (node) {
      node.remove();
    });
    var text = document.createElement("p");
    text.className = "chat-text chat-text--retracted";
    text.textContent = "Message retiré";
    bubble.insertBefore(text, bubble.querySelector(".chat-meta"));
  }

  function notice(text) {
    var line = document.createElement("p");
    line.className = "chat-notice";
    line.setAttribute("role", "alert");
    line.textContent = text;
    return line;
  }

  function stop(text) {
    if (stopped) {
      return;
    }
    stopped = true;
    schedule();
    var head = root.querySelector("[data-page-head]");
    if (head && text) {
      head.insertAdjacentElement("afterend", notice(text));
    }
    if (compose) {
      compose.querySelectorAll("button:not([data-reconnect]), textarea, input[type=file]").forEach(function (field) {
        field.disabled = true;
      });
    }
  }

  /* Texte en cours d'écriture quand le groupe est archivé : gardé à l'écran, à copier (cas
     limite de la spec ; même bloc que la page rendue sans script). */
  function kept(value) {
    var box = document.createElement("div");
    box.className = "chat-kept";
    var label = document.createElement("label");
    label.setAttribute("for", "chat-kept-text");
    label.textContent = KEPT;
    var field = document.createElement("textarea");
    field.id = "chat-kept-text";
    field.className = "chat-kept-text";
    field.readOnly = true;
    field.rows = 3;
    field.value = value;
    box.appendChild(label);
    box.appendChild(field);
    return box;
  }

  function readOnly(text) {
    if (compose) {
      var typed = compose.querySelector("textarea");
      var draft = typed && typed.value.trim() ? typed.value : "";
      var replacement = notice(text || ARCHIVED);
      compose.replaceWith(replacement);
      if (draft) {
        replacement.insertAdjacentElement("afterend", kept(draft));
      }
      compose = null;
    }
    list.querySelectorAll(".chat-actions").forEach(function (node) { node.remove(); });
    /* Groupe archivé : plus de pouce à mettre ; ceux déjà mis restent lisibles. */
    list.querySelectorAll("form[data-thumb]").forEach(function (form) {
      var button = form.querySelector("button");
      if (button) {
        button.disabled = true;
      }
      var count = form.querySelector(".chat-thumb-count");
      form.hidden = !count || count.hidden;
    });
    stopped = true;
    schedule();
  }

  function refresh() {
    if (stopped || document.visibilityState !== "visible") {
      return;
    }
    if (polling) {
      again = true;
      return;
    }
    polling = true;
    var inUse = Date.now() - lastUse < IN_USE;
    var url = root.getAttribute("data-poll") + "?apres=" + last + "&depuis=" + oldest + "&actif=" + (inUse ? "1" : "0");
    var sentAt = taps;
    request(url).then(function (result) {
      if (!result || !result.ok) {
        return;
      }
      var data = result.body;
      add(data.html, data.last, returning);
      returning = false;
      (data.retracted || []).forEach(retract);
      if (data.thumbs) {
        refreshThumbs(data.thumbs, sentAt);
      }
      if (data.writable === false) {
        readOnly(data.notice);
      }
      if (data.more) {
        again = true;
      }
    }).catch(function () {
      return null;
    }).finally(function () {
      polling = false;
      if (again && !stopped) {
        again = false;
        refresh();
      }
    });
  }

  /* Pouces d'un message (FR-029) : nombre, le sien (bouton enfoncé), noms écrits et liste
     entière ; les éléments rendus par chat/_thumbs.html. */
  function showThumbs(id, state) {
    var container = list.querySelector('[data-thumbs="' + id + '"]');
    if (!container) {
      return;
    }
    var count = state ? state.count : 0;
    var button = container.querySelector("button.chat-thumb");
    if (button) {
      var mine = Boolean(state && state.mine);
      button.setAttribute("aria-pressed", mine ? "true" : "false");
      var wanted = container.querySelector("input[name=pouce]");
      if (wanted) {
        wanted.value = mine ? "0" : "1";
      }
    } else {
      container.hidden = count === 0;
    }
    container.querySelectorAll(".chat-thumb-count").forEach(function (node) {
      node.textContent = String(count);
      if (button) {
        node.hidden = count === 0;
      }
    });
    var names = container.querySelector(".chat-thumb-names");
    if (names) {
      names.hidden = count === 0;
      names.title = state ? state.names : "";
      var shown = names.querySelector("[data-shown]");
      if (shown) {
        shown.textContent = state ? state.shown : "";
      }
      var full = names.querySelector("[data-names]");
      if (full) {
        full.textContent = state ? "Pouces : " + state.names : "";
      }
    }
  }

  /* Le rafraîchissement porte les pouces de chaque message affiché qui en a ; les autres
     reviennent à zéro, sauf un message touché par un appui parti après lui (revue R9). */
  function refreshThumbs(states, sentAt) {
    list.querySelectorAll("[data-thumbs]").forEach(function (container) {
      var id = container.getAttribute("data-thumbs");
      if ((lastTap[id] || 0) > sentAt) {
        return;
      }
      showThumbs(id, states[id] || null);
    });
  }

  function schedule() {
    window.clearInterval(timer);
    timer = null;
    if (!stopped && document.visibilityState === "visible") {
      timer = window.setInterval(refresh, PERIOD);
    }
  }

  function away() {
    if (stopped || !navigator.sendBeacon) {
      return;
    }
    var data = new FormData();
    data.append("csrfmiddlewaretoken", token());
    navigator.sendBeacon(root.getAttribute("data-away"), data);
  }

  ["keydown", "pointerdown", "touchstart", "wheel", "scroll"].forEach(function (name) {
    document.addEventListener(name, function () { lastUse = Date.now(); }, {capture: true, passive: true});
  });

  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") {
      lastUse = Date.now();
      returning = true;
      refresh();
    } else {
      away();
    }
    schedule();
  });
  window.addEventListener("pagehide", away);

  /* « Messages précédents » sans quitter la page. */
  var olderLink = root.querySelector("[data-older-link]");
  if (olderLink) {
    olderLink.addEventListener("click", function (event) {
      event.preventDefault();
      if (olderLink.getAttribute("aria-busy") === "true") {
        return;
      }
      olderLink.setAttribute("aria-busy", "true");
      request(root.getAttribute("data-older") + "?avant=" + oldest).then(function (result) {
        if (!result || !result.ok) {
          return;
        }
        prepend(result.body.html);
        if (typeof result.body.oldest === "number") {
          oldest = result.body.oldest;
          olderLink.setAttribute("href", olderLink.getAttribute("href").replace(/avant=\d+/, "avant=" + oldest));
        }
        if (!result.body.more) {
          olderLink.parentNode.remove();
        }
      }).catch(function () {
        return null;
      }).finally(function () {
        olderLink.removeAttribute("aria-busy");
      });
    });
  }

  /* « Couper » et « Rétablir les notifications » (R53-2) : la réponse porte le mot du bouton et la
     phrase. Une page arrêtée (session terminée) garde le formulaire ordinaire. */
  var muteLine = root.querySelector("[data-mute-line]");

  function muteSaid(text) {
    if (muteLine) {
      inPlace(function () {
        muteLine.textContent = text;
        muteLine.hidden = false;
      });
    }
    say(text);
  }

  root.addEventListener("submit", function (event) {
    var form = event.target;
    if (event.defaultPrevented || stopped || !form.matches || !form.matches("form[data-mute]")) {
      return;
    }
    event.preventDefault();
    if (form.getAttribute("aria-busy") === "true") {
      return;
    }
    form.setAttribute("aria-busy", "true");
    request(form.action, {method: "POST", body: new FormData(form)}).then(function (result) {
      if (!result) {
        return;
      }
      if (!result.ok || typeof result.body.muted !== "boolean") {
        muteSaid(MUTE_FAILED);
        return;
      }
      form.querySelector("input[name=muted]").value = result.body.muted ? "0" : "1";
      form.querySelector("button").firstChild.nodeValue = result.body.button;
      muteSaid(result.body.line);
    }).catch(function () {
      muteSaid(MUTE_FAILED);
    }).finally(function () {
      form.removeAttribute("aria-busy");
    });
  });

  /* Pouce (lot L7, FR-028) : hors de l'arrêt de request() ; un échec ne ferme jamais la
     conversation (un sous-traitant reçoit 403 pour un message introuvable, revue R4) : le
     rafraîchissement suivant dit l'état réel. Retiré entre-temps : le message est retiré de
     l'écran ; groupe archivé : lecture seule. */
  function thumbFailed() {
    var line = root.querySelector("[data-errors]");
    if (line) {
      line.textContent = THUMB_FAILED;
      line.hidden = false;
    }
    say(THUMB_FAILED);
  }

  root.addEventListener("submit", function (event) {
    var form = event.target;
    if (event.defaultPrevented || !form.matches || !form.matches("form[data-thumb]")) {
      return;
    }
    event.preventDefault();
    var button = form.querySelector("button");
    if (!button || button.disabled || stopped) {
      return;
    }
    var id = form.getAttribute("data-thumbs");
    taps += 1;
    lastTap[id] = taps;
    button.disabled = true;
    window.fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      credentials: "same-origin",
      redirect: "manual",
      cache: "no-store",
      headers: {"Accept": "application/json", "X-CSRFToken": token()}
    }).then(function (response) {
      if (response.status === 409) {
        readOnly(ARCHIVED);
        return;
      }
      if (!response.ok || response.type === "opaqueredirect") {
        thumbFailed();
        return;
      }
      return response.json().then(function (body) {
        if (body.retracted) {
          retract(String(body.retracted));
          say("Ce message a été retiré.");
        } else if (body.thumbs) {
          showThumbs(id, body.thumbs[id] || null);
          var line = root.querySelector("[data-errors]");
          if (line && line.textContent === THUMB_FAILED) {
            line.textContent = "";
            line.hidden = true;
          }
        }
      });
    }).catch(thumbFailed).finally(function () {
      if (!stopped) {
        button.disabled = false;
      }
    });
  });

  /* Retrait de son message (menu « Actions du message »). */
  root.addEventListener("submit", function (event) {
    var form = event.target;
    if (event.defaultPrevented || !form.matches || !form.matches("form[data-retract]")) {
      return;
    }
    event.preventDefault();
    var item = form.closest("li[data-id]");
    request(form.action, {method: "POST", body: new FormData(form)}).then(function (result) {
      if (!result) {
        return;
      }
      if (result.ok && item) {
        retract(item.getAttribute("data-id"));
        say("Message retiré.");
      } else if (result.status === 409) {
        readOnly(ARCHIVED);
      } else {
        say("Le retrait n'a pas abouti : réessayez.");
      }
    }).catch(function () {
      say("Le retrait n'a pas abouti : réessayez.");
    });
  });

  if (compose) {
    var text = compose.querySelector("textarea");
    var files = compose.querySelector("input[type=file]");
    var chosen = compose.querySelector("[data-chosen]");
    var errors = compose.querySelector("[data-errors]");
    var send = compose.querySelector(".chat-send");
    var tokenField = compose.querySelector("input[name=token]");
    var sendingLine = compose.querySelector("[data-sending]");

    /* Tailles contrôlées avant l'envoi (revue R10, D-516) : limites et messages viennent du
       serveur, dans le champ ; rien ne part au-delà, le texte reste. Le serveur refait tout. */
    var tooLarge = function (atChoice) {
      if (!files || !files.files.length) {
        return [];
      }
      var maxFile = Number(files.getAttribute("data-max-file"));
      var maxVideo = Number(files.getAttribute("data-max-video"));
      var maxTotal = Number(files.getAttribute("data-max-total"));
      if (!maxFile || !maxVideo || !maxTotal) {
        return [];
      }
      var videoTypes = (files.getAttribute("data-video-types") || "").split(",");
      var chosenFiles = Array.prototype.slice.call(files.files);
      if (atChoice) {
        // Au choix, une photo ne compte pas encore : le téléphone la réduit avant l'envoi.
        chosenFiles = chosenFiles.filter(function (file) {
          return !(file.type && file.type.indexOf("image/") === 0);
        });
      }
      var sum = chosenFiles.reduce(function (total, file) { return total + file.size; }, 0);
      if (sum > maxTotal) {
        return [files.getAttribute("data-too-large-total")];
      }
      var messages = [];
      chosenFiles.forEach(function (file) {
        var dot = file.name.lastIndexOf(".");
        var extension = dot >= 0 ? file.name.slice(dot).toLowerCase() : "";
        var video = videoTypes.indexOf(file.type) >= 0 || videoTypes.indexOf(extension) >= 0;
        if (file.size > (video ? maxVideo : maxFile)) {
          var message = files.getAttribute(video ? "data-too-large-video" : "data-too-large-file");
          messages.push(message.replace("{name}", () => file.name)); // nom tel quel, « $& » compris
        }
      });
      return messages;
    };

    var showErrors = function (messages, latest) {
      if (!errors) {
        return;
      }
      errors.textContent = messages.join(" ");
      errors.hidden = messages.length === 0;
      // Un envoi déjà servi : un lien rouvre la conversation dans sa dernière version (D-665).
      if (latest && messages.length) {
        var link = document.createElement("a");
        link.href = window.location.pathname + window.location.search;
        link.textContent = LATEST;
        errors.appendChild(document.createTextNode(" "));
        errors.appendChild(link);
      }
    };

    /* Un fichier trop lourd est dit dès son choix, avant tout envoi (constat R52-1), vidéos et
       total compris, avec les limites et les messages de ``tooLarge`` ; pas une photo, que le
       téléphone réduit avant l'envoi. Le serveur refait le contrôle. */
    var heavy = function () {
      return tooLarge(true);
    };

    /* Fichiers choisis (R53-3, D-703) : une case par fichier, dans l'ordre du champ ; une photo
       en vignette, un PDF ou une vidéo par son nom. Sa croix n'enlève que lui ; le texte reste. */
    var tiles = [];
    var before = [];  // déjà choisis quand on rouvre le choix : ils restent, les nouveaux s'ajoutent
    var removing = false;
    var drawing = Promise.resolve();

    var inField = function () {
      return Array.prototype.slice.call(files.files);
    };

    /* Le champ ne contient plus que ``wanted`` ; faux si ce navigateur ne sait pas le faire. */
    var setField = function (wanted) {
      try {
        var transfer = new DataTransfer();
        wanted.forEach(function (file) { transfer.items.add(file); });
        files.files = transfer.files;
        return true;
      } catch (error) {
        return false;
      }
    };

    /* Petite image carrée d'une photo ; refusée si le navigateur ne sait pas la lire. */
    var preview = function (file) {
      return new Promise(function (resolve, reject) {
        var reader = new FileReader();
        reader.onerror = reject;
        reader.onload = function () {
          var image = new Image();
          image.onerror = reject;
          image.onload = function () {
            var side = Math.min(image.naturalWidth, image.naturalHeight);
            var canvas = document.createElement("canvas");
            canvas.width = canvas.height = PREVIEW;
            var context = canvas.getContext("2d");
            context.fillStyle = "#ffffff";  // transparence sur fond blanc, comme la photo envoyée
            context.fillRect(0, 0, PREVIEW, PREVIEW);
            context.drawImage(
              image, (image.naturalWidth - side) / 2, (image.naturalHeight - side) / 2, side, side,
              0, 0, PREVIEW, PREVIEW
            );
            resolve(canvas.toDataURL("image/jpeg", 0.8));
            canvas.width = canvas.height = 0;  // mémoire rendue tout de suite (Safari)
          };
          image.src = reader.result;
        };
        reader.readAsDataURL(file);
      });
    };

    /* « Retirer photo-2.jpg » ; deux fichiers du même nom (« image.jpg » sur un iPhone) disent leur
       rang. */
    var nameTiles = function () {
      tiles.forEach(function (tile, index) {
        var twin = tiles.some(function (other) { return other !== tile && other.name === tile.name; });
        var name = "Retirer " + tile.name + (twin ? " (" + (index + 1) + ")" : "");
        tile.clear.title = name;
        tile.clear.firstChild.textContent = name;
      });
      var line = chosen.querySelector(".chat-chosen-count");
      line.textContent = tiles.length > 1 ? tiles.length + " fichiers joints" : "";
      line.hidden = tiles.length < 2;
      chosen.hidden = tiles.length === 0;
    };

    var remove = function (tile) {
      var index = tiles.indexOf(tile);
      if (index < 0) {
        return;
      }
      var left = inField().filter(function (file, position) { return position !== index; });
      if (left.length && setField(left)) {
        tiles.splice(index, 1);
        tile.item.remove();
      } else {  // le dernier, ou un navigateur qui ne sait qu'en vider le champ
        files.value = "";
        showChosen();
      }
      removing = true;
      files.dispatchEvent(new Event("change", {bubbles: true}));  // core/field.js prépare le reste
      removing = false;
      nameTiles();
      if (document.activeElement !== text) {  // en écrivant, le clavier du téléphone reste
        var next = tiles[index] || tiles[index - 1];
        (next ? next.clear : files).focus();
      }
      say("Fichier retiré : " + tile.name + ".");
    };

    var addTile = function (file) {
      var photo = Boolean(file.type) && file.type.indexOf("image/") === 0;
      var video = Boolean(file.type) && file.type.indexOf("video/") === 0;
      var item = element("li", "chat-chosen-file " + (photo ? "chat-chosen-file--photo i-image" : video ? "i-video" : "i-file"));
      if (photo) {
        drawing = drawing.then(function () {  // l'une après l'autre : la mémoire du téléphone
          return tiles.indexOf(tile) < 0 ? null : preview(file).then(function (source) {
            var image = new Image();
            image.alt = file.name;
            image.src = source;
            item.insertBefore(image, item.firstChild);
          });
        }).catch(function () { return null; });  // illisible ici : la case garde l'icône
      } else {
        var name = element("span", "chat-doc-name");
        var letters = Array.from(file.name.normalize("NFC"));  // jamais au milieu d'une lettre
        var cut = Math.max(0, letters.length - NAME_END);
        name.title = file.name;
        name.appendChild(element("span", "chat-doc-start", letters.slice(0, cut).join("")));
        name.appendChild(element("span", "chat-doc-end", letters.slice(cut).join("")));
        item.appendChild(name);
        item.appendChild(element("span", "chat-doc-size", video ? "Vidéo" : /\.pdf$/i.test(file.name) ? "PDF" : "Fichier"));
      }
      var clear = element("button", "chat-chosen-clear");
      clear.type = "button";
      clear.appendChild(element("span", "visually-hidden"));
      item.appendChild(clear);
      var tile = {name: file.name, item: item, clear: clear};
      clear.addEventListener("click", function () { remove(tile); });
      tiles.push(tile);
      chosen.querySelector("ul").appendChild(item);
    };

    /* Cases du choix actuel ; les ``same`` premières sont déjà là et restent. */
    var showChosen = function (same) {
      if (!chosen || !files) {
        return;
      }
      if (!chosen.firstChild) {
        chosen.appendChild(element("p", "chat-chosen-count"));
        chosen.appendChild(element("ul", "chat-chosen-list"));
      }
      tiles.splice(same || 0).forEach(function (tile) { tile.item.remove(); });
      inField().slice(tiles.length).forEach(addTile);
      nameTiles();
    };

    if (files) {
      files.addEventListener("click", function () {
        before = sending ? [] : inField();  // ceux d'un envoi en cours partent sans attendre
      });
      files.addEventListener("cancel", function () { before = []; });
      files.addEventListener("change", function () {
        if (!removing) {
          var added = before.length > 0 && setField(before.concat(inField()));
          showChosen(added && before.length === tiles.length ? before.length : 0);
          before = [];
          if (tiles.length) {
            say(tiles.length === 1 ? "1 fichier joint." : tiles.length + " fichiers joints.");
          }
        }
        showErrors(heavy());  // dit dès le choix ; les refus d'avant parlaient d'un autre choix
      });
      if (files.files.length) {
        showChosen();  // gardés par le navigateur au retour en arrière : jamais joints sans être vus
      }
    }

    /* Clavier du téléphone (R53-5, D-709) : pendant qu'on écrit, le champ prend la place des onglets
       (« data-typing », site.css). Il ne la rend qu'après le geste en cours : au moment où l'on
       touche « Envoyer », le champ perd le clavier, le bouton remontait sous le doigt et l'appui se
       perdait. Qui lisait le dernier message le lit encore. */
    var atEnd = function () {  // le dernier message se voit au-dessus du champ (marge de 12 px)
      var page = document.documentElement;
      return page.scrollHeight - (window.scrollY + window.innerHeight) < 13;
    };
    var readsNewest = atEnd();
    var height = compose.offsetHeight;  // du champ, au dernier contrôle
    var pressed = false;
    /* Safari pose le clavier par-dessus la page et la fait glisser lui-même : tant qu'il est là, la
       faire défiler cacherait le champ derrière lui. */
    var viewport = window.visualViewport;
    var covered = function () {
      return Boolean(viewport) && window.innerHeight - viewport.height * viewport.scale > 100;
    };
    var settle = function () {
      height = compose ? compose.offsetHeight : 0;
      if (readsNewest && !atEnd() && !covered()) {
        toEnd();
      }
    };
    var rest = function () {
      window.setTimeout(function () {
        if (compose && !pressed && document.activeElement !== text && compose.hasAttribute("data-typing")) {
          compose.removeAttribute("data-typing");
          settle();
        }
      }, 0);
    };
    text.addEventListener("focus", function () {
      if (compose) {
        compose.setAttribute("data-typing", "");
      }
    });
    text.addEventListener("blur", rest);
    document.addEventListener("pointerdown", function () { pressed = true; });
    ["pointerup", "pointercancel"].forEach(function (name) {
      document.addEventListener(name, function () {
        pressed = false;
        rest();
      });
    });
    window.addEventListener("scroll", function () {
      if (!compose || compose.offsetHeight === height) {  // sinon, le champ grandit : voir settle
        readsNewest = atEnd();
      }
    }, {passive: true});
    /* Clavier ouvert ou fermé : selon le navigateur, la fenêtre change de hauteur, ou seulement sa
       partie visible (« visualViewport »). */
    var wasCovered = false;
    var resized = function () {
      var now = covered();
      if (document.activeElement === text || (wasCovered && !now)) {
        settle();
      }
      wasCovered = now;
    };
    window.addEventListener("resize", resized);
    if (viewport) {
      viewport.addEventListener("resize", resized);
    }
    if (window.ResizeObserver) {  // le champ grandit : photos choisies, texte sur plusieurs lignes
      new ResizeObserver(settle).observe(compose);
    }

    /* Entrée envoie au pointeur fin (souris) ; Maj+Entrée va à la ligne ; au téléphone,
       Entrée va toujours à la ligne. */
    var finePointer = window.matchMedia && window.matchMedia("(pointer: fine)").matches;
    text.addEventListener("keydown", function (event) {
      if (!finePointer || event.key !== "Enter" || event.shiftKey || event.isComposing) {
        return;
      }
      event.preventDefault();
      if (typeof compose.requestSubmit === "function") {
        compose.requestSubmit();
      } else if (send) {
        send.click();
      }
    });

    compose.addEventListener("submit", function (event) {
      if (event.defaultPrevented) {
        return;
      }
      event.preventDefault();
      if (sending || stopped) {
        return;
      }
      if (!text.value.trim() && !(files && files.files.length)) {
        showErrors([EMPTY]);
        text.focus();
        return;
      }
      var refused = tooLarge();
      if (refused.length) {
        showErrors(refused);
        return;
      }
      sending = true;
      compose.setAttribute("data-busy", "");  // les croix des fichiers qui partent disparaissent
      if (send) {
        send.disabled = true;
      }
      if (sendingLine && files && files.files.length) {
        sendingLine.hidden = false;  // « Envoi en cours… » jusqu'à la réponse (D-516)
      }
      var data = new FormData(compose);
      data.set("apres", String(last));
      var sentText = text.value;
      var sentFiles = files ? files.files : null;
      request(compose.action, {method: "POST", body: data}).then(function (result) {
        if (!result) {
          return;
        }
        if (!result.ok) {
          showErrors(result.body.errors && result.body.errors.length ? result.body.errors : [FAILED], result.body.latest);
          if (result.status === 409) {
            readOnly(ARCHIVED);
          }
          return;
        }
        if (text.value === sentText) {
          text.value = "";
        }
        if (files && files.files === sentFiles) {
          files.value = "";
          showChosen();
        }
        showErrors([]);
        if (tokenField && result.body.token) {
          tokenField.value = result.body.token;
        }
        add(result.body.html, result.body.last);
        toEnd();
        if (result.body.more) {
          refresh();
        }
      }).catch(function () {
        showErrors([FAILED]);
      }).finally(function () {
        sending = false;
        compose.removeAttribute("data-busy");
        if (sendingLine) {
          sendingLine.hidden = true;
        }
        if (send && !stopped) {
          send.disabled = false;
        }
      });
    });
  }

  if (!window.location.hash) {
    arrive();
  }
  if (compose) {
    readsNewest = atEnd();
  }
  schedule();
})();

/* Une photo s'ouvre en grand à la place de la conversation (D-679) : le message commencé attend dans
   cet onglet et revient avec elle. Des fichiers déjà joints ne se gardent pas d'une page à l'autre :
   la photo s'ouvre alors à côté. */
(function () {
  "use strict";

  var root = document.querySelector("[data-chat]");
  var text = document.querySelector("[data-compose] textarea");
  if (!root || !text) {
    return;
  }
  var name = "fildeau-message-" + root.getAttribute("data-draft");

  function stored(action) {
    try {
      return action(window.sessionStorage);
    } catch (error) {
      return null; // stockage refusé : comme avant
    }
  }

  var draft = stored(function (storage) {
    var value = storage.getItem(name);
    storage.removeItem(name);
    return value;
  });
  if (draft && !text.value) {
    text.value = draft;
  }

  root.addEventListener("click", function (event) {
    var photo = event.target.closest && event.target.closest("a.chat-photo");
    if (!photo) {
      return;
    }
    var files = document.querySelector("[data-compose] input[type=file]");
    if (files && files.files && files.files.length) {
      photo.target = "_blank";
    } else if (text.value.trim()) {
      stored(function (storage) { storage.setItem(name, text.value); });
    }
  });
})();
