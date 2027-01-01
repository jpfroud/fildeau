/* Formulaires envoyés par HTMX (D-040) : un message clair quand l'envoi n'aboutit pas.
   L'écran ne change pas : la saisie et les photos choisies restent, et le jeton d'envoi
   garantit qu'un nouvel essai n'enregistre rien deux fois. Une page déjà envoyée qui revient à
   l'écran prend un jeton neuf (D-566). Sans eval ni HTML injecté. */
(function () {
  "use strict";

  var KEPT = " Votre saisie est gardée : réessayez. Rien ne sera enregistré deux fois.";
  var UNSURE = " : l'enregistrement n'est pas confirmé. "; // suivi de « data-retry »
  var MESSAGES = {
    network: "Pas de réseau, ou réseau trop faible : l'enregistrement n'est pas confirmé." + KEPT,
    timeout: "Le réseau est trop lent : l'enregistrement n'est pas confirmé." + KEPT,
    tooLarge: "Envoi trop lourd : choisissez moins de photos à la fois.",
    gone: "Cette intervention a été annulée ou confiée à quelqu'un d'autre : revenez à « Mon planning ».",
    server: "Le serveur n'a pas pu enregistrer pour l'instant." + KEPT
  };

  function formOf(event) {
    var element = event.detail && event.detail.elt;
    if (!element) {
      return null;
    }
    return element.tagName === "FORM" ? element : element.closest("form");
  }

  function slot(form, name) {
    return form ? form.querySelector("[data-" + name + "]") : null;
  }

  /* Pendant l'envoi : « Envoi en cours… », ou la phrase écrite par le formulaire dans
     « data-sending » (« Vérification en cours… », import d'Excel, D-736). */
  function progress(sending) {
    return sending.getAttribute("data-sending") || "Envoi en cours…";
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

  function show(event, text) {
    var target = slot(formOf(event), "send-error");
    if (target) {
      dropConfirmations();
      target.textContent = text;
      target.hidden = false;
    }
  }

  /* L'envoi est peut-être arrivé : un formulaire sans jeton dit lui-même, dans « data-retry », quoi
     regarder avant de renvoyer (l'acompte, D-911). */
  function unsure(event, text, why) {
    var form = formOf(event);
    var retry = form && form.getAttribute("data-retry");
    show(event, retry ? why + UNSURE + retry : text);
  }

  document.addEventListener("htmx:afterSwap", function (event) {
    var detail = event.detail || {};
    var verb = detail.requestConfig ? String(detail.requestConfig.verb || "").toLowerCase() : "";
    if (!verb || verb === "get") {
      return;
    }
    var target = detail.target || event.target;
    if (target && target.querySelector && target.querySelector('[aria-invalid="true"], .errorlist li')) {
      dropConfirmations();
      return;
    }
    document.querySelectorAll("[data-send-error]").forEach(function (box) {
      box.hidden = true;
      box.textContent = "";
    });
    document.querySelectorAll(".send-check").forEach(function (note) {
      note.parentNode.removeChild(note);
    });
  });

  document.addEventListener("htmx:beforeRequest", function (event) {
    var form = formOf(event);
    var target = slot(form, "send-error");
    var sending = slot(form, "sending");
    if (target) {
      target.hidden = true;
      target.textContent = "";
    }
    if (sending) {
      sending.textContent = progress(sending);
    }
  });

  document.addEventListener("htmx:sendError", function (event) {
    var form = formOf(event);
    var own = form && form.getAttribute("data-unsent"); // sa propre phrase (import)
    unsure(event, own || MESSAGES.network, "Pas de réseau, ou réseau trop faible");
  });

  document.addEventListener("htmx:timeout", function (event) {
    unsure(event, MESSAGES.timeout, "Le réseau est trop lent");
  });

  document.addEventListener("htmx:responseError", function (event) {
    var status = event.detail.xhr ? event.detail.xhr.status : 0;
    var text = MESSAGES.server;
    if (status >= 500) {
      unsure(event, text, "Le serveur a un problème");
      return;
    }
    if (status === 413) {
      text = MESSAGES.tooLarge;
    } else if (status === 403 || status === 404) {
      var form = formOf(event);
      text = (form && form.getAttribute("data-gone")) || MESSAGES.gone; // sa propre phrase (chantier)
    }
    show(event, text);
  });

  /* Photos : avancement de l'envoi, utile sur un réseau lent. Tout est parti : le formulaire qui a
     sa propre phrase la reprend, c'est au serveur de travailler. */
  document.addEventListener("htmx:xhr:progress", function (event) {
    var sending = slot(formOf(event), "sending");
    var detail = event.detail || {};
    if (sending && detail.lengthComputable && detail.total > 0) {
      var part = Math.floor((100 * detail.loaded) / detail.total);
      var own = part >= 100 && sending.getAttribute("data-sending");
      sending.textContent = own || "Envoi en cours… " + part + " %";
    }
  });

  /* Photos préparées dans le téléphone avant l'envoi (T1, D-150) : 2048 points au plus sur le
     grand côté, en JPEG, comme le serveur les garde. L'envoi part en quelques secondes même
     sur un réseau faible ; une photo que le téléphone sait lire (HEIC de l'iPhone) part en
     JPEG ; une photo préparée part sans ses informations (position, appareil). Un JPEG déjà
     petit part tel quel. Lecture par une adresse data: (CSP inchangée). Le serveur recontrôle
     et réduit chaque photo reçue : si le téléphone n'y arrive pas, l'original part. */
  var LONGEST = 2048;
  /* 700 Ko : 8 s au plus en « 4G lente » (750 kbit/s montant), préparation comprise sous 15 s
     même sur un téléphone lent (SC-001). Une photo courante fait 300 à 600 Ko à 0,82. */
  var BUDGET = 700 * 1024;
  var QUALITIES = [0.82, 0.72, 0.62, 0.52, 0.42];
  var pending = new WeakMap();

  function readAsDataUrl(file) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(reader.result); };
      reader.onerror = function () { reject(reader.error); };
      reader.readAsDataURL(file);
    });
  }

  function loadImage(url) {
    return new Promise(function (resolve, reject) {
      var image = new Image();
      image.onload = function () { resolve(image); };
      image.onerror = function () { reject(new Error("illisible")); };
      image.src = url;
    });
  }

  function jpegOf(canvas, quality) {
    return new Promise(function (resolve) {
      canvas.toBlob(resolve, "image/jpeg", quality);
    });
  }

  function jpegName(name) {
    var dot = name.lastIndexOf(".");
    return (dot > 0 ? name.slice(0, dot) : name || "photo") + ".jpg";
  }

  /* La photo réduite, ou l'originale si le navigateur ne sait pas la lire ou la réduire. Un
     document qui n'est pas une image (un PDF joint à un message, spec 012) part tel quel, sans
     essai de lecture ; un fichier sans type est essayé comme avant. */
  function reduced(file) {
    if (file.type && file.type.indexOf("image/") !== 0) {
      return Promise.resolve(file);
    }
    var canvas = document.createElement("canvas");
    if (!canvas.getContext || !canvas.toBlob || typeof File !== "function") {
      return Promise.resolve(file);
    }
    return readAsDataUrl(file).then(loadImage).then(function (image) {
      var width = image.naturalWidth;
      var height = image.naturalHeight;
      if (!width || !height) {
        return file;
      }
      if (file.type === "image/jpeg" && file.size <= BUDGET && Math.max(width, height) <= LONGEST) {
        return file; // déjà à la taille gardée : pas de seconde compression
      }
      var scale = Math.min(1, LONGEST / Math.max(width, height));
      canvas.width = Math.max(1, Math.round(width * scale));
      canvas.height = Math.max(1, Math.round(height * scale));
      var context = canvas.getContext("2d");
      context.fillStyle = "#ffffff"; // transparence sur fond blanc, comme le serveur
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.imageSmoothingEnabled = true;
      context.imageSmoothingQuality = "high";
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      var best = null;
      var attempt = function (index) {
        return jpegOf(canvas, QUALITIES[index]).then(function (blob) {
          if (blob && (!best || blob.size < best.size)) {
            best = blob;
          }
          if (blob && blob.size > BUDGET && index + 1 < QUALITIES.length) {
            return attempt(index + 1);
          }
          return best;
        });
      };
      return attempt(0).then(function (blob) {
        canvas.width = 0; // mémoire rendue tout de suite (Safari)
        canvas.height = 0;
        if (!blob) {
          return file;
        }
        return new File([blob], jpegName(file.name), { type: "image/jpeg", lastModified: file.lastModified });
      });
    }).catch(function () {
      return file;
    });
  }

  /* Au-delà de 30 s pour une photo, l'original part : le bouton ne reste jamais bloqué. */
  function reducedInTime(file) {
    return Promise.race([
      reduced(file),
      new Promise(function (resolve) {
        setTimeout(function () { resolve(file); }, 30000);
      })
    ]);
  }

  function reducedAll(files) {
    var results = [];
    var chain = Promise.resolve();
    files.forEach(function (file) {
      chain = chain.then(function () { // l'une après l'autre : la mémoire du téléphone
        return reducedInTime(file).then(function (result) { results.push(result); });
      });
    });
    return chain.then(function () { return results; });
  }

  function replaceFiles(input, files) {
    try {
      var transfer = new DataTransfer();
      files.forEach(function (file) { transfer.items.add(file); });
      input.files = transfer.files;
    } catch (error) {
      // Navigateur sans DataTransfer : les originaux partent.
    }
  }

  /* Boutons d'envoi inactifs pendant la préparation ; seuls ceux mis inactifs ici reviennent. */
  function setPreparing(form, delta) {
    var count = (pending.get(form) || 0) + delta;
    pending.set(form, count);
    var status = slot(form, "preparing");
    if (!status && count > 0 && form.querySelector(".actions")) {
      status = document.createElement("p");
      status.className = "hint file-sending";
      status.setAttribute("data-preparing", "");
      status.setAttribute("role", "status");
      status.textContent = "Préparation de la photo…";
      form.querySelector(".actions").insertAdjacentElement("beforebegin", status);
    }
    if (status) {
      status.hidden = count === 0;
    }
    if (count > 0) {
      form.querySelectorAll("button[type=submit]:enabled, button:not([type]):enabled").forEach(function (button) {
        button.disabled = true;
        button.setAttribute("data-prepared-off", "");
      });
    } else {
      form.querySelectorAll("button[data-prepared-off]").forEach(function (button) {
        button.disabled = false;
        button.removeAttribute("data-prepared-off");
      });
    }
  }

  // Choix qui s'ajoutent (data-adds) : préparés l'un après l'autre. Une photo légère prise pendant
  // que les précédentes se préparent encore ne passe pas devant elles.
  var adding = new WeakMap();

  function inTurn(form, prepare) {
    var turn = (adding.get(form) || Promise.resolve()).then(prepare);
    adding.set(form, turn.catch(function () {})); // la suivante passe quand même
    return turn;
  }

  document.addEventListener("change", function (event) {
    var input = event.target;
    if (!input.matches || !input.matches("input[type=file][data-reduce]")) {
      return;
    }
    // Chaque nouveau choix, même vide, rend caduque la préparation en cours : une photo
    // retirée entre-temps ne revient pas.
    var run = String(Number(input.getAttribute("data-reduce-run") || "0") + 1);
    input.setAttribute("data-reduce-run", run);
    if (!input.files.length || typeof DataTransfer !== "function") {
      return;
    }
    var form = input.form;
    if (form) {
      setPreparing(form, 1);
    }
    var adds = input.hasAttribute("data-adds");
    var chosen = Array.prototype.slice.call(input.files); // lus tout de suite : le champ est vidé ensuite
    var prepare = function () { return reducedAll(chosen); };
    (adds && form ? inTurn(form, prepare) : prepare()).then(function (files) {
      if (adds) {
        // Photos montrées avant l'envoi (core/photo_pick.js) : chaque choix s'ajoute aux autres.
        input.dispatchEvent(new CustomEvent("photos:ready", { bubbles: true, detail: { files: files } }));
      } else if (input.getAttribute("data-reduce-run") === run) {
        // Choix changé entre-temps : seul le dernier compte.
        replaceFiles(input, files);
      }
    }).finally(function () {
      if (form) {
        setPreparing(form, -1);
      }
    });
  });

  /* Un fichier trop lourd se dit dès le choix, et rien ne part (R49-5, R49-6, D-845) : la limite et
     la phrase sont celles du serveur, écrites dans le champ. Une photo que le téléphone allège ne
     compte qu'au moment de l'envoi. La conversation et « Ajouter un document » ont leur contrôle. */
  function heavy(input, atChoice) {
    var most = Number(input.getAttribute("data-max-file"));
    var mostVideo = Number(input.getAttribute("data-max-video")) || most;
    var mostTotal = Number(input.getAttribute("data-max-total"));
    var videos = (input.getAttribute("data-video-types") || "").split(",");
    var sum = 0;
    var found = "";
    Array.prototype.forEach.call(input.files || [], function (file) {
      if (atChoice && input.hasAttribute("data-reduce") && file.type.indexOf("image/") === 0) {
        return;
      }
      var dot = file.name.lastIndexOf(".");
      var video = (file.type && videos.indexOf(file.type) >= 0) || (dot > 0 && videos.indexOf(file.name.slice(dot).toLowerCase()) >= 0);
      sum += file.size;
      if (!found && file.size > (video ? mostVideo : most)) {
        found = (input.getAttribute(video ? "data-too-large-video" : "data-too-large-file") || "")
          .replace("{name}", function () { return file.name; }); // nom tel quel, « $& » compris
      }
    });
    return found || (mostTotal && sum > mostTotal ? input.getAttribute("data-too-large-total") || "" : "");
  }

  function limited(form) {
    return !form || form.matches(".chat-compose, [data-max-total]")
      ? [] : Array.prototype.slice.call(form.querySelectorAll("input[type=file][data-max-file]"));
  }

  function tellHeavy(input, words) {
    var place = input.closest(".file-tile") || input;
    var note = place.nextElementSibling;
    if (!note || !note.hasAttribute("data-heavy")) {
      if (!words) {
        return;
      }
      note = document.createElement("p");
      note.className = "limit-note";
      note.setAttribute("data-heavy", "");
      note.setAttribute("role", "alert");
      place.insertAdjacentElement("afterend", note);
    }
    note.textContent = words;
  }

  document.addEventListener("change", function (event) {
    var input = event.target;
    if (input.matches && input.matches("input[type=file][data-max-file]") && limited(input.form).indexOf(input) >= 0) {
      tellHeavy(input, heavy(input, true));
    }
  });

  document.addEventListener("submit", function (event) {
    var first = null;
    limited(event.target).forEach(function (input) {
      var words = heavy(input, false);
      tellHeavy(input, words);
      first = first || (words ? input : null);
    });
    if (first) {
      event.preventDefault();
      event.stopImmediatePropagation();
      first.focus();
      (first.closest(".file-tile") || first).scrollIntoView({ block: "center" });
    }
  }, true);

  /* Envoi ordinaire d'un fichier : la page dit qu'il part et combien il pèse, jusqu'à la réponse. */
  window.addEventListener("submit", function (event) {
    var form = event.target;
    var sum = 0;
    if (event.defaultPrevented) {
      return;
    }
    limited(form).forEach(function (input) {
      Array.prototype.forEach.call(input.files || [], function (file) { sum += file.size; });
    });
    if (!sum) {
      return;
    }
    var line = form.querySelector("[data-file-sending]") || document.createElement("p");
    var weight = sum < 1000 * 1024
      ? Math.max(Math.round(sum / 1024), 1) + "\u00a0Ko"
      : (sum / (1024 * 1024)).toLocaleString("fr-CH", { maximumFractionDigits: 1 }) + "\u00a0Mo";
    line.className = "hint file-sending";
    line.setAttribute("data-file-sending", "");
    line.setAttribute("role", "status");
    if (!line.parentNode) {
      var actions = form.querySelector(".actions");
      if (actions) {
        actions.insertAdjacentElement("beforebegin", line);
      } else {
        form.appendChild(line);
      }
    }
    line.textContent = "Envoi en cours… " + weight + ". Gardez cette page ouverte.";
  });

  window.addEventListener("pageshow", function () {
    document.querySelectorAll("[data-file-sending]").forEach(function (line) { line.remove(); });
  });

  /* Rien ne part pendant la préparation (avant HTMX, en phase de capture). */
  document.addEventListener("submit", function (event) {
    if ((pending.get(event.target) || 0) > 0) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);

  /* Retour en arrière (D-566) : le navigateur peut rendre la page telle qu'il l'a gardée, avec le
     jeton de son envoi, qui a déjà servi. Elle est alors redemandée au serveur, qui en donne un
     neuf. Jamais envoyée, ou restée sans réponse de HTMX, elle garde sa saisie et son jeton. */
  var sent = false;

  function carriesToken(form) {
    return !!(form && form.querySelector("input[name=token]"));
  }

  document.addEventListener("htmx:afterRequest", function (event) {
    var xhr = event.detail && event.detail.xhr;
    if (xhr && xhr.getResponseHeader("HX-Redirect") && carriesToken(formOf(event))) {
      sent = true; // reçu : la réponse mène à une autre page
    }
  });

  // Envoi ordinaire. Sur la fenêtre, après les autres écouteurs : HTMX et la discussion ont déjà
  // arrêté les leurs.
  window.addEventListener("submit", function (event) {
    if (!event.defaultPrevented && carriesToken(event.target)) {
      sent = true;
    }
  });

  window.addEventListener("pageshow", function (event) {
    if (event.persisted && sent) {
      // Jamais reload() : une page revenue avec une erreur renverrait son formulaire.
      window.location.replace(window.location.pathname + window.location.search);
    }
  });
})();

// Tuile des fichiers et des photos (D-367) : écrit sous le nom du champ ce qui est choisi (le nom
// du fichier, ou leur nombre), à la place du texte du navigateur, caché sous la tuile.
(function () {
  "use strict";
  function describe(input) {
    var tile = input.closest(".file-tile");
    var line = tile && tile.querySelector("[data-file-status]");
    if (!line) {
      return;
    }
    // « photo », « image » (un logo) ou « fichier », comme le texte écrit par le gabarit.
    var noun = line.getAttribute("data-file-status");
    var empty = { photo: "Aucune photo choisie", image: "Aucune image choisie" }[noun];
    var many = { photo: " photos choisies", image: " images choisies" }[noun];
    var count = input.files ? input.files.length : 0;
    if (!count) {
      line.textContent = empty || "Aucun fichier choisi";
    } else if (count === 1) {
      line.textContent = input.files[0].name;
    } else {
      line.textContent = count + (many || " fichiers choisis");
    }
  }
  document.addEventListener("change", function (event) {
    var input = event.target;
    if (input.matches && input.matches(".file-tile input[type=file]")) {
      describe(input);
    }
  });
  // Retour en arrière : le navigateur peut garder les fichiers choisis.
  Array.prototype.forEach.call(document.querySelectorAll(".file-tile input[type=file]"), describe);
})();

// « Contient des prix » coché impose « Bureau seulement » tout de suite (C-G11) : le rond
// « Montré à l'équipe » du même formulaire se grise tant que la case reste cochée, et l'aide du
// groupe, avec les deux ronds, dit pourquoi (R34-1). La case porte le nom du groupe de ronds
// (data-office-only) ; le serveur refait le contrôle.
(function () {
  "use strict";
  var OTHER = "data-other-words";  // l'aide habituelle du groupe, gardée le temps du refus

  function explain(radio) {
    var group = radio.closest("fieldset");
    var help = group && group.querySelector(".helptext");
    if (!help || !radio.labels.length || radio.disabled === help.hasAttribute(OTHER)) {
      return;
    }
    if (radio.disabled) {
      help.setAttribute(OTHER, help.textContent);
      help.textContent = radio.labels[0].textContent.trim() + "\u00a0: impossible avec des prix.";
    } else {
      help.textContent = help.getAttribute(OTHER);
      help.removeAttribute(OTHER);
    }
  }

  function apply(prices) {
    var group = prices.getAttribute("data-office-only");
    var radios = prices.form ? prices.form.querySelectorAll("input[type=radio]") : [];
    Array.prototype.forEach.call(radios, function (radio) {
      if (radio.name !== group) {
        return;
      }
      if (radio.value === "equipe") {
        radio.disabled = prices.checked;
        explain(radio);
      } else if (prices.checked) {
        radio.checked = true;
      }
    });
  }
  document.addEventListener("change", function (event) {
    var input = event.target;
    if (input.matches && input.matches("input[data-office-only]")) {
      apply(input);
    }
  });
  Array.prototype.forEach.call(document.querySelectorAll("input[data-office-only]"), apply);
})();

/* Intervenants avec la journée de chacun (spéc. 023), équipe d'une étape de chantier (D-684) : la
   liste revient du serveur quand un jour change. Une case cochée ou décochée pendant ce temps
   reste comme la personne l'a laissée : la réponse ne connaît que les cases cochées au moment de
   la demande. */
(function () {
  "use strict";

  var chosen = null;

  function boxes(list) {
    return list ? list.querySelectorAll("input[name='workers'], input[name='team']") : [];
  }

  document.addEventListener("htmx:beforeSwap", function (event) {
    var list = event.detail && event.detail.target;
    if (!list || list.id !== "workers-day") {
      return;
    }
    chosen = {};
    Array.prototype.forEach.call(boxes(list), function (input) {
      chosen[input.value] = input.checked;
    });
  });
  document.addEventListener("htmx:afterSwap", function () {
    if (!chosen) {
      return;
    }
    var kept = chosen;
    chosen = null;
    Array.prototype.forEach.call(boxes(document.getElementById("workers-day")), function (input) {
      if (Object.prototype.hasOwnProperty.call(kept, input.value)) {
        input.checked = kept[input.value];
      }
    });
  });
})();

/* Partie repliée sur un écran étroit seulement (« Pièces jointes » de « Nouvelle intervention »,
   spéc. 023, D-468) : ouverte dans la page, donc sans script et dès la largeur donnée ; repliée
   ici en dessous, à l'arrivée et dans chaque morceau de page que HTMX apporte (observations d'une
   étape, D-803). Une partie qui revient avec une erreur n'a pas data-fold-below. */
(function () {
  "use strict";

  function fold(root) {
    Array.prototype.forEach.call(root.querySelectorAll("details[data-fold-below]"), function (part) {
      if (!window.matchMedia("(min-width: " + part.getAttribute("data-fold-below") + ")").matches) {
        part.open = false;
      }
    });
  }

  fold(document);
  document.addEventListener("htmx:afterSwap", function (event) {
    fold(event.target);
  });
})();

/* Un champ plein le dit (liste C2, P44-1, D-667) : à sa limite, le navigateur ne laisse plus rien
   entrer, sans un mot ; un objet collé s'arrêtait au milieu d'un mot, jusque sur le rapport de la
   régie. « 80 lettres au plus. » s'écrit sous le champ, y compris quand on revient sur un champ déjà
   plein, et part dès qu'une place se libère. Un nombre, un code, un téléphone ou une recherche ne le
   disent pas : leur longueur est connue, ou rien n'est enregistré. */
(function () {
  "use strict";

  var FIELDS = "input[maxlength], textarea[maxlength]";
  var SILENT = 'input:is([type="search"], [type="tel"], [type="password"], [inputmode="numeric"], [inputmode="decimal"], [autocomplete="one-time-code"])';

  // « 2 000 » : une espace insécable tous les trois chiffres.
  function count(limit) {
    return String(limit).replace(/\B(?=(\d{3})+$)/g, "\u00a0");
  }

  function tell(event) {
    var input = event.target;
    if (!input.matches || !input.matches(FIELDS) || input.matches(SILENT) || input.readOnly) {
      return;
    }
    var note = input.nextElementSibling;
    if (!note || !note.hasAttribute("data-limit")) {
      // Vide dès l'arrivée dans le champ : le lecteur d'écran lit ensuite ce qui s'y écrit.
      note = document.createElement("p");
      note.className = "limit-note";
      note.setAttribute("data-limit", "");
      note.setAttribute("role", "status");
      input.insertAdjacentElement("afterend", note);
    }
    var words = input.value.length >= input.maxLength ? count(input.maxLength) + " lettres au plus." : "";
    if (note.textContent !== words) {
      note.textContent = words;
    }
  }

  document.addEventListener("focusin", tell);
  document.addEventListener("input", tell);
})();

/* « ‹ » ramène à la liste d'où l'on vient, à la même place et avec sa recherche (liste C2,
   R45-8, R22-7, D-669) : quand la page d'avant est cette liste (sa recherche, sa page, comprises), c'est le retour du navigateur, qui rend aussi la hauteur. */
(function () {
  "use strict";

  document.addEventListener("click", function (event) {
    var link = event.target && event.target.closest ? event.target.closest("a.back[href]") : null;
    if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    var before;
    try {
      before = new URL(document.referrer);
    } catch (error) {
      return;
    }
    var target = new URL(link.href, window.location.href);
    if (before.origin === window.location.origin && before.pathname === target.pathname && window.history.length > 1) {
      event.preventDefault();
      window.history.back();
    }
  });
})();

/* L'heure de fin se propose une heure après le début (recette R26-1, D-830), tant qu'elle est vide
   ou qu'elle est restée celle proposée. */
(function () {
  "use strict";

  document.addEventListener("change", function (event) {
    var start = event.target;
    var end = start && start.dataset && start.dataset.proposesEnd ? document.getElementById(start.dataset.proposesEnd) : null;
    var parts = /^([0-9]{2}):([0-9]{2})/.exec(start && start.value ? start.value : "");
    if (!end || !parts || (end.value && end.value !== end.dataset.proposed)) {
      return;
    }
    var minutes = Math.min(Number(parts[1]) * 60 + Number(parts[2]) + 60, 23 * 60 + 59);
    end.value = String(Math.floor(minutes / 60)).padStart(2, "0") + ":" + String(minutes % 60).padStart(2, "0");
    end.dataset.proposed = end.value;
  });
})();
