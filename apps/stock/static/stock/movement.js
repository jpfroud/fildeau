// Stock après l'ajout ou la correction, pendant la saisie (F8) : « Stock après cet ajout :
// 27 m ». La quantité se lit comme au serveur (parse_quantity) : « 1,5 » ou « 1.5 », espaces
// et apostrophes retirés, deux décimales au plus ; sinon rien n'est montré (le serveur dit
// l'erreur à l'envoi). Calcul en centièmes, écriture comme quantity_text (virgule, « − »).
(function () {
  "use strict";
  var aid = document.querySelector("[data-stock-current]");
  var input = document.getElementById("id_quantity");
  if (!aid || !input) return;
  var out = aid.querySelector("[data-stock-after]");
  var unit = aid.getAttribute("data-stock-unit") || "";
  var units = aid.getAttribute("data-stock-units") || unit; // « boîtes », dès 2 (D-690)
  var adds = aid.getAttribute("data-stock-mode") === "add";
  var current = Math.round(Number(aid.getAttribute("data-stock-current")) * 100);
  if (!out || !isFinite(current)) return;

  function cents(text) {
    var cleaned = String(text).trim().replace(/,/g, ".").replace(/['\s]/g, "");
    if (!/^\d+(\.\d{1,2})?$/.test(cleaned)) return null;
    return Math.round(Number(cleaned) * 100);
  }

  function written(value) {
    var size = Math.abs(value);
    var whole = Math.floor(size / 100);
    var rest = size % 100;
    var text = String(whole);
    if (rest) text += "," + String(rest < 10 ? "0" + rest : rest).replace(/0$/, "");
    return (value < 0 ? "\u2212" : "") + text + " " + (size < 200 ? unit : units);
  }

  function show() {
    var typed = cents(input.value);
    if (typed === null || (adds && typed <= 0)) {
      out.textContent = "";
      return;
    }
    if (adds) {
      out.textContent = "Stock après cet ajout : " + written(current + typed) + ".";
      return;
    }
    var gap = typed - current;
    var change = gap === 0 ? "sans changement" : written(Math.abs(gap)) + (gap > 0 ? " de plus" : " de moins");
    out.textContent = "Stock après cette correction : " + written(typed) + " (" + change + ").";
  }

  input.addEventListener("input", show);
  show();
})();
