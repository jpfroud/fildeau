/* Zone de signature du client (F1, D-192) : au doigt, au stylet ou à la souris, sans
   bibliothèque. Les traits sont gardés en coordonnées entières d'un cadre de 1000 × 400 dans
   le champ caché « strokes » du formulaire : le serveur les relit strictement et dessine
   lui-même l'image ; aucune image ne part du téléphone. Chargé par base.html (comme field.js :
   un script du gabarit ne s'exécuterait pas après un échange de HTMX) et démarré pour chaque
   zone [data-signature] sur htmx:load, donc aussi sur la page revenue d'un envoi refusé, qui
   redessine les traits gardés (R12). Sans eval ni HTML injecté ; aucun style en ligne. */
(function () {
  "use strict";

  var WIDTH = 1000;
  var HEIGHT = 400;
  var LINE = 6; // épaisseur dans le cadre, comme l'image du serveur
  var STEP = 3; // un point n'est gardé que s'il s'éloigne assez du précédent
  var MAX_STROKES = 100;
  var MAX_POINTS = 5000;
  var COLOR = "#f4f8fb";

  function clamp(value, low, high) {
    return Math.min(high, Math.max(low, value));
  }

  function read(text) {
    var data;
    try {
      data = JSON.parse(text || "[]");
    } catch (error) {
      return [];
    }
    if (!Array.isArray(data)) {
      return [];
    }
    return data.filter(function (stroke) {
      return Array.isArray(stroke) && stroke.length && stroke.every(function (point) {
        return Array.isArray(point) && point.length === 2 &&
          Number.isInteger(point[0]) && Number.isInteger(point[1]);
      });
    });
  }

  function setup(zone) {
    if (zone.hasAttribute("data-signature-ready")) {
      return;
    }
    var form = zone.closest("form");
    var input = form ? form.querySelector("input[name='strokes']") : null;
    var canvas = zone.querySelector("canvas");
    var clear = zone.querySelector("[data-signature-clear]");
    if (!input || !canvas || !canvas.getContext) {
      return;
    }
    zone.setAttribute("data-signature-ready", "");
    zone.hidden = false;
    var context = canvas.getContext("2d");
    var strokes = read(input.value);
    var points = strokes.reduce(function (sum, stroke) { return sum + stroke.length; }, 0);
    var current = null;
    var pointer = null;

    // « Signer ici » et la corbeille (T-E16) : l'invitation jusqu'au premier trait, la corbeille
    // ensuite.
    function mark() {
      zone.classList.toggle("is-signed", strokes.length > 0);
    }

    function save() {
      input.value = strokes.length ? JSON.stringify(strokes) : "";
      mark();
    }
    mark();

    function scale() {
      return canvas.width / WIDTH;
    }

    function dot(point) {
      var factor = scale();
      context.beginPath();
      context.arc(point[0] * factor, point[1] * canvas.height / HEIGHT, LINE * factor / 2, 0, 2 * Math.PI);
      context.fill();
    }

    function segment(from, to) {
      var factor = scale();
      var vertical = canvas.height / HEIGHT;
      context.beginPath();
      context.moveTo(from[0] * factor, from[1] * vertical);
      context.lineTo(to[0] * factor, to[1] * vertical);
      context.stroke();
    }

    function style() {
      context.lineCap = "round";
      context.lineJoin = "round";
      context.lineWidth = LINE * scale();
      context.strokeStyle = COLOR;
      context.fillStyle = COLOR;
    }

    function draw() {
      context.clearRect(0, 0, canvas.width, canvas.height);
      style();
      strokes.forEach(function (stroke) {
        dot(stroke[0]);
        for (var index = 1; index < stroke.length; index += 1) {
          segment(stroke[index - 1], stroke[index]);
        }
      });
    }

    // À l'échelle de l'écran (devicePixelRatio) ; une autre taille redessine les mêmes traits.
    function size() {
      var box = canvas.getBoundingClientRect();
      if (!box.width || !box.height) {
        return;
      }
      var ratio = window.devicePixelRatio || 1;
      var width = Math.round(box.width * ratio);
      var height = Math.round(box.height * ratio);
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      draw();
    }

    function at(event) {
      var box = canvas.getBoundingClientRect();
      return [
        clamp(Math.round((event.clientX - box.left) / box.width * WIDTH), 0, WIDTH),
        clamp(Math.round((event.clientY - box.top) / box.height * HEIGHT), 0, HEIGHT)
      ];
    }

    // « Le client signe » resserre la page sur ce que lit le client (recette R13-3, R13-4,
    // D-761, site.css) : ce qui part au-dessus ferait monter la zone ou le choix sous le doigt ;
    // la page défile d'autant, aussi dans Safari d'iPhone, qui ne le fait pas seul (D-404).
    function steady(anchor, change) {
      var before = anchor.getBoundingClientRect().top;
      change();
      var moved = anchor.getBoundingClientRect().top - before;
      if (moved) {
        window.scrollBy(0, moved);
      }
    }

    var chosen = form.querySelector("input[name='proof']:checked");
    form.querySelectorAll("input[name='proof']").forEach(function (radio) {
      radio.addEventListener("change", function () {
        var previous = chosen;
        chosen = radio;
        if (previous === radio) {
          return;
        }
        // La page d'avant le choix, le temps de la mesurer : aucun événement n'en part.
        if (previous) {
          previous.checked = true;
        } else {
          radio.checked = false;
        }
        steady(radio.labels && radio.labels.length ? radio.labels[0] : radio, function () {
          radio.checked = true;
        });
      });
    });

    // Tracer choisit « Le client signe » (plan, §Signature). Pendant ce premier trait, ce qui
    // ne sert qu'à l'ouvrier reste à sa place, invisible (.is-steady) : la page ne se resserre
    // qu'au doigt levé, la zone tenue au même endroit.
    function chooseSignature() {
      var choice = form.querySelector("input[name='proof'][value='signature']");
      if (choice && !choice.checked) {
        zone.classList.add("is-steady");
        choice.checked = true;
        chosen = choice;
      }
    }

    function settle() {
      if (zone.classList.contains("is-steady")) {
        steady(canvas, function () {
          zone.classList.remove("is-steady");
        });
      }
    }

    canvas.addEventListener("pointerdown", function (event) {
      if (pointer !== null || strokes.length >= MAX_STROKES || points >= MAX_POINTS) {
        return;
      }
      event.preventDefault();
      pointer = event.pointerId;
      if (canvas.setPointerCapture) {
        canvas.setPointerCapture(pointer);
      }
      current = [at(event)];
      strokes.push(current);
      points += 1;
      mark();
      chooseSignature();
      style();
      dot(current[0]);
    });

    canvas.addEventListener("pointermove", function (event) {
      if (current === null || event.pointerId !== pointer) {
        return;
      }
      event.preventDefault();
      var next = at(event);
      var last = current[current.length - 1];
      if (Math.abs(next[0] - last[0]) + Math.abs(next[1] - last[1]) < STEP || points >= MAX_POINTS) {
        return;
      }
      current.push(next);
      points += 1;
      segment(last, next);
    });

    function end(event) {
      if (current === null || event.pointerId !== pointer) {
        return;
      }
      current = null;
      pointer = null;
      save();
      settle();
    }
    canvas.addEventListener("pointerup", end);
    canvas.addEventListener("pointercancel", end);

    // iOS : sans ces écouteurs non passifs, le doigt ferait défiler la page (R3) ; dans la zone
    // seulement, le reste de la page défile normalement.
    ["touchstart", "touchmove"].forEach(function (type) {
      canvas.addEventListener(type, function (event) {
        event.preventDefault();
      }, { passive: false });
    });

    if (clear) {
      clear.addEventListener("click", function () {
        strokes = [];
        points = 0;
        current = null;
        pointer = null;
        save();
        draw();
      });
    }

    if (window.ResizeObserver) {
      new window.ResizeObserver(size).observe(canvas);
    } else {
      window.addEventListener("resize", size);
    }
    size();
  }

  function start(root) {
    if (!root || !root.querySelectorAll) {
      return;
    }
    if (root.matches && root.matches("[data-signature]")) {
      setup(root);
    }
    root.querySelectorAll("[data-signature]").forEach(setup);
  }

  document.addEventListener("htmx:load", function (event) {
    start(event.detail && event.detail.elt ? event.detail.elt : document);
  });
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { start(document); });
  } else {
    start(document);
  }
})();
