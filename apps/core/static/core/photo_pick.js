/* Photos choisies, avant l'envoi (recette R33-1, R33-5, R33-7 ; D-682) : chacune se voit en petit
   et se retire ; un nouveau choix s'ajoute aux autres. Ce qui manque (le texte, une photo) est dit
   avant l'envoi, sous son champ. Quand le serveur refuse, la page revient et les photos restent :
   HTMX garde les deux champs et leur liste (hx-preserve). Toutes partent par le champ de la
   galerie, dans l'ordre montré ; le serveur refait chaque contrôle. Sans script, ou sur un
   navigateur sans DataTransfer, les deux champs ordinaires. Sans eval ni HTML injecté. */
(function () {
  "use strict";

  var PICK = "form[data-photo-pick]";
  var MOST = 10; // comme le serveur (MAX_FILES)
  var SIDE = 160; // points d'une photo en petit : nette sur un téléphone, légère en mémoire

  try {
    new DataTransfer(); // manque aux navigateurs d'avant 2021
  } catch (error) {
    return;
  }

  var kept = new WeakMap(); // la liste gardée par HTMX → ses photos
  var waiting = new WeakMap(); // la même → choix encore en préparation (core/field.js)
  var drawing = Promise.resolve(); // une photo à la fois : la mémoire du téléphone

  function partsOf(form) {
    var list = form.querySelector("[data-picked]");
    var gallery = form.querySelector("input[type=file][name=gallery]");
    var camera = form.querySelector("input[type=file][name=camera]");
    if (!list || !gallery || !camera) {
      return null;
    }
    if (!kept.has(list)) {
      kept.set(list, []);
    }
    return { form: form, list: list, gallery: gallery, camera: camera, photos: kept.get(list) };
  }

  function pickOf(element) {
    var form = element && element.form;
    return form && form.matches(PICK) ? partsOf(form) : null;
  }

  function make(tag, className, text) {
    var element = document.createElement(tag);
    if (className) {
      element.className = className;
    }
    if (text) {
      element.textContent = text;
    }
    return element;
  }

  /* Les photos en petit ------------------------------------------------------------------ */

  function read(file) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(reader.result); };
      reader.onerror = function () { reject(reader.error); };
      reader.readAsDataURL(file); // adresse data: (CSP inchangée)
    });
  }

  function load(url) {
    return new Promise(function (resolve, reject) {
      var image = new Image();
      image.onload = function () { resolve(image); };
      image.onerror = function () { reject(new Error("illisible")); };
      image.src = url;
    });
  }

  // Adresse data: de la photo en petit, carrée de ``side`` points ; refusée si ce navigateur ne sait
  // pas la lire. Sert aussi au champ d'une conversation (chat/chat.js, D-703).
  function small(file, side) {
    var drawn = drawing.then(function () {
      return read(file).then(load).then(function (image) {
        var canvas = document.createElement("canvas");
        var scale = side / Math.min(image.naturalWidth, image.naturalHeight);
        var width = image.naturalWidth * scale;
        var height = image.naturalHeight * scale;
        canvas.width = side;
        canvas.height = side;
        var context = canvas.getContext("2d");
        context.fillStyle = "#ffffff";
        context.fillRect(0, 0, side, side);
        context.imageSmoothingQuality = "high";
        context.drawImage(image, (side - width) / 2, (side - height) / 2, width, height);
        var url = canvas.toDataURL("image/jpeg", 0.75);
        canvas.width = 0; // mémoire rendue tout de suite (Safari)
        canvas.height = 0;
        return url;
      });
    });
    drawing = drawn.catch(function () {}); // la suivante passe quand même
    return drawn;
  }
  window.fildeauSmallPhoto = small;

  function draw(photo) {
    small(photo.file, SIDE).then(function (url) {
      photo.image.src = url;
      photo.item.classList.add("picked-item--drawn");
    }).catch(function () {
      // Que ce navigateur ne sait pas montrer : son nom la dit, et elle part quand même.
    });
  }

  function number(parts) {
    var many = parts.photos.length;
    parts.photos.forEach(function (photo, index) {
      photo.image.alt = "Photo " + (index + 1) + " sur " + many;
      photo.remove.firstChild.textContent = "Retirer la photo " + (index + 1);
    });
  }

  function said(parts, left) {
    var line = parts.list.querySelector(".picked-count");
    var many = parts.photos.length;
    var text = many ? many + (many > 1 ? " photos choisies" : " photo choisie") : "";
    if (left) {
      text = MOST + " photos au plus à la fois\u00a0: " +
        (left > 1 ? "les " + left + " dernières ne sont pas prises." : "la dernière n'est pas prise.");
    }
    line.textContent = text;
    line.classList.toggle("picked-count--full", left > 0);
  }

  // Une seule vérité, la liste montrée : tout part par la galerie, l'appareil est vidé.
  function write(parts) {
    var transfer = new DataTransfer();
    parts.photos.forEach(function (photo) { transfer.items.add(photo.file); });
    parts.gallery.files = transfer.files;
    parts.camera.value = "";
    [parts.gallery, parts.camera].forEach(function (input) {
      var line = input.closest(".file-tile").querySelector("[data-file-status]");
      if (line) {
        line.textContent = "Aucune photo choisie"; // caché par la feuille de style quand il y en a
      }
    });
  }

  function same(one, two) {
    return one.name === two.name && one.size === two.size && one.lastModified === two.lastModified;
  }

  function frame(parts) {
    if (!parts.list.querySelector(".picked-list")) {
      var line = make("p", "picked-count");
      line.setAttribute("role", "status");
      parts.list.appendChild(line);
      parts.list.appendChild(make("ul", "picked-list"));
    }
    return parts.list.querySelector(".picked-list");
  }

  function show(parts, file) {
    var photo = { file: file, item: make("li", "picked-item"), image: make("img", "picked-photo") };
    photo.remove = make("button", "picked-remove i-x");
    photo.remove.type = "button";
    photo.remove.appendChild(make("span", "visually-hidden"));
    photo.item.appendChild(photo.image);
    photo.item.appendChild(make("span", "picked-name", file.name));
    photo.item.appendChild(photo.remove);
    photo.remove.addEventListener("click", function () { takeOut(photo); });
    parts.photos.push(photo);
    frame(parts).appendChild(photo.item);
    draw(photo);
  }

  function add(parts, files) {
    var left = 0;
    files.forEach(function (file) {
      if (parts.photos.some(function (photo) { return same(photo.file, file); })) {
        return; // déjà choisie
      }
      if (parts.photos.length >= MOST) {
        left += 1;
        return;
      }
      show(parts, file);
    });
    frame(parts);
    write(parts);
    number(parts);
    said(parts, left);
    settle(parts);
  }

  function takeOut(photo) {
    var form = photo.item.closest("form");
    var parts = form && partsOf(form);
    var rank = parts ? parts.photos.indexOf(photo) : -1;
    if (rank < 0) {
      return;
    }
    parts.photos.splice(rank, 1);
    photo.item.parentNode.removeChild(photo.item);
    write(parts);
    number(parts);
    said(parts, 0);
    settle(parts);
    var next = parts.photos[rank] || parts.photos[rank - 1];
    (next ? next.remove : parts.gallery).focus();
  }

  /* Ce qui est à corriger, écrit comme par le serveur ------------------------------------ */

  function describe(field, id, on) {
    var ids = (field.getAttribute("aria-describedby") || "").split(/\s+/).filter(function (one) {
      return one && one !== id;
    });
    if (on) {
      ids.push(id);
      field.setAttribute("aria-invalid", "true");
    } else {
      field.removeAttribute("aria-invalid");
    }
    if (ids.length) {
      field.setAttribute("aria-describedby", ids.join(" "));
    } else {
      field.removeAttribute("aria-describedby");
    }
  }

  function tell(field, text) {
    var box = field.closest(".field");
    var id = field.id + "_error";
    var list = document.getElementById(id);
    if (!list) {
      list = make("ul", "errorlist");
      list.id = id;
      box.appendChild(list);
    }
    list.textContent = "";
    list.appendChild(make("li", "", text));
    box.classList.add("has-error");
    describe(field, id, true);
  }

  function clear(field) {
    var id = field.id + "_error";
    var list = document.getElementById(id);
    if (list) {
      list.parentNode.removeChild(list);
    }
    field.closest(".field").classList.remove("has-error");
    describe(field, id, false);
    // Plus rien à corriger : le message du haut n'a plus de raison d'être.
    var banner = field.form.querySelector(".errors[data-fields]");
    if (banner && !field.form.querySelector(".has-error")) {
      banner.parentNode.removeChild(banner);
    }
  }

  // Le message des photos s'en va quand il y en a une et que plus aucune refusée ne reste.
  function settle(parts) {
    var refused = parts.photos.some(function (photo) {
      return photo.item.classList.contains("picked-item--refused");
    });
    if (parts.photos.length && !refused) {
      clear(parts.gallery);
      clear(parts.camera);
    }
  }

  document.addEventListener("input", function (event) {
    var field = event.target;
    if (field.matches && field.matches(PICK + " [data-needed]") && field.value.trim()) {
      clear(field);
    }
  });

  document.addEventListener("submit", function (event) {
    var form = event.target;
    var parts = form.matches(PICK) ? partsOf(form) : null;
    if (!parts) {
      return;
    }
    var missing = [];
    Array.prototype.forEach.call(form.querySelectorAll("[data-needed]"), function (field) {
      if (!field.value.trim()) {
        missing.push(field);
        tell(field, field.getAttribute("data-needed"));
      }
    });
    var needed = form.getAttribute("data-needs-photo");
    var chosen = parts.photos.length || parts.gallery.files.length || parts.camera.files.length;
    if (needed && !chosen) {
      missing.push(parts.gallery);
      tell(parts.gallery, needed);
    }
    if (!missing.length && !waiting.get(parts.list)) {
      return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
    if (missing.length) {
      missing[0].closest(".field").scrollIntoView({ block: "center" });
      missing[0].focus({ preventScroll: true });
    }
  }, true);

  /* Les choix, préparés par core/field.js puis ajoutés ici -------------------------------- */

  document.addEventListener("change", function (event) {
    var parts = pickOf(event.target);
    if (!parts || event.target.type !== "file") {
      return;
    }
    if (event.target.files.length) {
      waiting.set(parts.list, (waiting.get(parts.list) || 0) + 1);
    } else {
      write(parts); // fermé sans choisir : ce qui était là reste
    }
  });

  document.addEventListener("photos:ready", function (event) {
    var parts = pickOf(event.target);
    if (parts) {
      waiting.set(parts.list, Math.max(0, (waiting.get(parts.list) || 0) - 1));
      add(parts, event.detail.files);
    }
  });

  /* La page arrive, ou revient avec un refus : les champs gardés prennent les messages du serveur,
     et chaque photo refusée est marquée (son rang dans l'envoi). */
  function arrive(form) {
    var parts = partsOf(form);
    if (!parts) {
      return;
    }
    [parts.gallery, parts.camera].forEach(function (input) {
      input.setAttribute("data-adds", ""); // core/field.js nous donne les photos préparées
      describe(input, input.id + "_error", !!document.getElementById(input.id + "_error"));
    });
    if (!parts.photos.length && parts.gallery.files.length) {
      add(parts, Array.prototype.slice.call(parts.gallery.files)); // gardées par le navigateur
    }
    var refused = form.querySelector("[data-refused-photos]");
    if (refused) {
      var ranks = refused.getAttribute("data-refused-photos").split(",");
      refused.removeAttribute("data-refused-photos"); // lu une fois : une photo retirée change les rangs
      parts.photos.forEach(function (photo, index) {
        photo.item.classList.toggle("picked-item--refused", ranks.indexOf(String(index + 1)) >= 0);
      });
    }
  }

  function start() {
    Array.prototype.forEach.call(document.querySelectorAll(PICK), arrive);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
  document.addEventListener("htmx:afterSwap", start);
})();
