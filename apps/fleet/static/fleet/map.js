/* Carte du jour (lot F12, spec 019, US1, FR-004 à FR-006, research.md R2 et R10).

   Le fond de carte est décrit par les attributs data- de la page : aucun hôte n'est écrit ici, et
   les tuiles partent sans référent. Les repères viennent de carte.json : des coordonnées et les
   identifiants des lieux de la liste, jamais un texte ; les fenêtres des repères sont faites de
   copies du texte de la liste (textContent), jamais de HTML reçu. Sans script, la liste suffit. */
(function () {
  "use strict";

  var area = document.getElementById("carte");
  if (!area || !window.L) {
    return;
  }
  var L = window.L;
  var GENEVA = [46.2044, 6.1432];
  var RETRY_MS = 5000;
  var failed = document.querySelector(".day-map-failed");
  var markerOf = {};
  var retried = false;
  var loaded = 0;
  var broken = 0;

  // Commandes en français : Leaflet les écrit en anglais (zoom, fermeture des fenêtres).
  var map = L.map(area, { scrollWheelZoom: false, zoomControl: false }).setView(GENEVA, 12);
  L.control.zoom({ zoomInTitle: "Agrandir la carte", zoomOutTitle: "Réduire la carte" }).addTo(map);
  map.attributionControl.setPrefix(false);
  // Ni repère ni fenêtre sous les boutons « + » et « − », en haut à gauche (constat R54-1) :
  // leur place reste libre à gauche quand la carte cadre les repères, et en haut quand une
  // fenêtre s'ouvre et que la carte se déplace pour la montrer. Boutons et repères grandissent
  // avec l'écran (D-726) : leur place aussi, jamais moins que pour des boutons de 44 px.
  var REM = parseFloat(window.getComputedStyle(document.documentElement).fontSize);
  var SCALE = Math.max(1, REM / 16 || 1);
  var FRAME = { paddingTopLeft: [60 * SCALE, 36 * SCALE], paddingBottomRight: [36 * SCALE, 36 * SCALE], maxZoom: 16 };
  var POPUP = { autoPanPaddingTopLeft: [50 * SCALE, 84 * SCALE], autoPanPaddingBottomRight: [10, 10] };
  map.on("popupopen", function (event) {
    var close = event.popup.getElement().querySelector(".leaflet-popup-close-button");
    if (close) {
      close.setAttribute("aria-label", "Fermer");
      close.setAttribute("title", "Fermer");
    }
  });
  var tiles = L.tileLayer(area.dataset.tiles, {
    attribution: area.dataset.attribution,
    minZoom: Number(area.dataset.minZoom),
    maxZoom: Number(area.dataset.maxZoom),
    maxNativeZoom: Number(area.dataset.maxNativeZoom),
    referrerPolicy: "no-referrer",
    // Écran fin (A-G20) : tuiles de résolution double, lettres nettes.
    detectRetina: true,
    className: "day-map-tiles"
  });
  var group = L.layerGroup().addTo(map);

  // Fond de carte en erreur : une phrase ; la liste reste complète.
  tiles.on("tileload", function () { loaded += 1; });
  tiles.on("tileerror", function () { broken += 1; });
  tiles.on("load", function () {
    failed.hidden = !(broken > 0 && loaded === 0);
  });
  tiles.addTo(map);

  // R-110 : le cadre peut changer de taille après la création de la carte (feuille de style
  // arrivée tard, tablette tournée) : Leaflet recalcule alors la sienne, une fois par image.
  var resizing = false;
  function resized() {
    if (resizing) {
      return;
    }
    resizing = true;
    window.requestAnimationFrame(function () {
      resizing = false;
      map.invalidateSize();
    });
  }
  if (window.ResizeObserver) {
    new window.ResizeObserver(resized).observe(area);
  } else {
    window.addEventListener("resize", resized);
  }
  window.addEventListener("load", resized);

  // Espaces ordinaires : le texte sert aussi au titre du repère (core/spacing.js, D-826).
  function text(row, selector) {
    var found = row.querySelector(selector);
    return found ? found.textContent.replace(/\u00a0/g, " ").trim() : "";
  }

  function popup(ids) {
    var box = document.createElement("div");
    box.className = "day-map-popup";
    var address = document.createElement("p");
    address.className = "day-map-popup-address";
    address.textContent = text(document.getElementById(ids[0]), ".day-place-address");
    box.appendChild(address);
    ids.forEach(function (id) {
      var row = document.getElementById(id);
      var item = document.createElement("p");
      var link = document.createElement("a");
      link.href = row.querySelector(".day-place-title").getAttribute("href");
      link.textContent = text(row, ".day-place-title");
      var line = document.createElement("span");
      line.textContent = text(row, ".day-place-line:not(.day-place-address)");
      item.appendChild(link);
      item.appendChild(line);
      box.appendChild(item);
    });
    return box;
  }

  function icon(count, kind) {
    var mark = document.createElement("span");
    mark.className = "day-map-pin day-map-pin--" + (kind === "step" ? "step" : "job");
    if (count > 1) {
      mark.textContent = String(count);
    }
    return L.divIcon({
      className: "day-map-marker",
      html: mark,
      iconSize: [30, 38],
      iconAnchor: [15, 36],
      popupAnchor: [0, -32]
    });
  }

  // Positions du jour (Direction seule) : un repère bleu par véhicule, dont la fenêtre reprend
  // le texte de sa rangée dans la liste « Véhicules (positions du jour) ».
  function vehicleIcon() {
    var mark = document.createElement("span");
    mark.className = "day-map-van i-van";
    return L.divIcon({
      className: "day-map-marker",
      html: mark,
      iconSize: [30, 30],
      iconAnchor: [15, 15],
      popupAnchor: [0, -14]
    });
  }

  function vehiclePopup(row) {
    var box = document.createElement("div");
    box.className = "day-map-popup";
    var name = document.createElement("p");
    name.className = "day-map-popup-address";
    name.textContent = text(row, ".day-vehicle-name");
    var line = document.createElement("p");
    line.textContent = text(row, ".day-vehicle-line");
    box.appendChild(name);
    box.appendChild(line);
    return box;
  }

  function showVehicles(items, bounds) {
    (Array.isArray(items) ? items : []).forEach(function (item) {
      var row = typeof item.id === "string" ? document.getElementById(item.id) : null;
      var point = [Number(item.lat), Number(item.lon)];
      if (!row || !row.classList.contains("day-vehicle") || !isFinite(point[0]) || !isFinite(point[1])) {
        return;
      }
      // Au-dessus des gouttes des lieux : un véhicule garé à l'adresse d'un lieu reste visible.
      var marker = L.marker(point, {
        icon: vehicleIcon(),
        title: text(row, ".day-vehicle-name"),
        keyboard: true,
        zIndexOffset: 1000
      });
      marker.bindPopup(function () { return vehiclePopup(row); }, POPUP);
      group.addLayer(marker);
      bounds.push(point);
    });
  }

  function show(data) {
    group.clearLayers();
    markerOf = {};
    var bounds = [];
    showVehicles(data.vehicles, bounds);
    (Array.isArray(data.markers) ? data.markers : []).forEach(function (item) {
      var ids = (Array.isArray(item.places) ? item.places : []).filter(function (id) {
        return typeof id === "string" && document.getElementById(id);
      });
      var point = [Number(item.lat), Number(item.lon)];
      if (!ids.length || !isFinite(point[0]) || !isFinite(point[1])) {
        return;
      }
      // Repère bleu pour une intervention, vert pour une étape de chantier (G5).
      var steps = ids.every(function (id) { return document.getElementById(id).dataset.kind === "step"; });
      var marker = L.marker(point, {
        icon: icon(ids.length, steps ? "step" : "job"),
        title: text(document.getElementById(ids[0]), ".day-place-address"),
        keyboard: true
      });
      marker.bindPopup(function () { return popup(ids); }, POPUP);
      group.addLayer(marker);
      ids.forEach(function (id) { markerOf[id] = marker; });
      bounds.push(point);
    });
    var rows = document.querySelectorAll(".day-place");
    var shown = 0;
    rows.forEach(function (row) {
      var placed = Boolean(markerOf[row.id]);
      shown += placed ? 1 : 0;
      row.querySelector(".day-place-unplaced").hidden = placed;
      row.querySelector(".day-place-show").hidden = !placed;
    });
    legend(shown, rows.length - shown, bounds.length, data.waiting > 0);
    if (bounds.length) {
      map.fitBounds(bounds, FRAME);
    }
    // Adresses laissées pour plus tard : une seule nouvelle demande, 5 secondes après.
    if (data.waiting > 0 && !retried) {
      retried = true;
      window.setTimeout(ask, RETRY_MS);
    }
  }

  // « 6 lieux sur la carte, 19 sans position » (G5) ; aucun repère, la recherche finie :
  // une phrase à la place de la carte (A-G20).
  function legend(shown, missing, marks, waiting) {
    var count = document.querySelector("[data-map-count]");
    var none = document.querySelector("[data-map-none]");
    var parts = [];
    if (shown) {
      parts.push(shown + (shown > 1 ? " lieux sur la carte" : " lieu sur la carte"));
    }
    if (missing) {
      parts.push(missing + " sans position");
    }
    if (count) {
      count.textContent = parts.length ? parts.join(", ") : "";
    }
    if (none) {
      var empty = !marks && !waiting;
      none.hidden = !empty;
      area.hidden = empty;
    }
  }

  function ask() {
    fetch(area.dataset.source, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("carte.json : " + response.status);
        }
        return response.json();
      })
      .then(show)
      .catch(function () {
        // Les repères manquent ; la liste reste complète.
      });
  }

  // Toucher un lieu de la liste (hors de ses liens) ou « Sur la carte » : son repère s'ouvre.
  function open(id) {
    var marker = markerOf[id];
    if (!marker) {
      return;
    }
    map.setView(marker.getLatLng(), Math.max(map.getZoom(), 15));
    marker.openPopup();
    area.scrollIntoView({ block: "nearest" });
  }

  document.querySelectorAll(".day-place").forEach(function (row) {
    row.addEventListener("click", function (event) {
      if (event.target.closest("a") || (event.target.closest("button") && !event.target.closest(".day-place-show"))) {
        return;
      }
      open(row.id);
    });
  });

  ask();
})();
