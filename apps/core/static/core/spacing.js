/* Espaces insécables à l'écran, une seule règle pour toutes les pages (D-826), la même que le filtre
   « unbroken » (core/templatetags/texts.py), qui sert au PDF : « guillemets » et leur mot, « ; : ? ! »,
   une plage d'heures, un nombre et son unité, « étage 1 », « du 02.12.2026 », le code postal et la
   ville ; un numéro « CH-2026-004 » n'est jamais coupé au tiret. Le texte montré seulement : ni champ,
   ni liste de choix, ni valeur envoyée. Sans ce fichier, la page se lit, les lignes se coupent
   n'importe où. */
(function () {
  "use strict";

  var SKIP = "script, style, textarea, select, option, pre, code, svg, [contenteditable], .file-name";
  var RULES = [
    [/(\d) (?=(?:h|min|Ko|Mo|Go|mm|cm|km|kg|m)(?![a-zà-ÿ²³0-9])|%)/g, "$1\u00a0"],
    [/(\d[ \u00a0]h) (?=\d\d(?!\d))/g, "$1\u00a0"],
    [/(^|\S) (?=[:;?!»])/g, "$1\u00a0"],
    [/« (?=\S)/g, "«\u00a0"],
    [/(\d) (?=–[ \u00a0]\d)/g, "$1\u00a0"],
    [/(\d[ \u00a0]–) (?=\d)/g, "$1\u00a0"],
    [/((?:^|[^A-Za-zÀ-ÿ])[Éé]tage) (?=-?\d)/g, "$1\u00a0"],
    [/((?:^|[^A-Za-zÀ-ÿ])(?:[DdAa]u|[Ll]e)) (?=\d\d\.\d\d)/g, "$1\u00a0"],
    [/((?:^|[^\d.])\d{4}) (?=[A-ZÀ-Ý][a-zà-ÿ])/g, "$1\u00a0"],
    [/(CHF) (?=-?\d)/g, "$1\u00a0"]
  ];
  var NUMBER = /(?:CH-)?\d{4}-\d{3,5}(?![\d-])/;

  // Un texte rangé en rangée (bouton, pastille) deviendrait trois éléments : il reste d'un bloc.
  function inRow(element) {
    return /flex|grid/.test(getComputedStyle(element).display);
  }

  function breakable(node) {
    return NUMBER.test(node.data) && !node.parentElement.closest(".nobr, .whole") && !inRow(node.parentElement);
  }

  function keepNumber(node) {
    var found = NUMBER.exec(node.data);
    if (!found) {
      return;
    }
    var number = found.index ? node.splitText(found.index) : node;
    var rest = number.data.length > found[0].length ? number.splitText(found[0].length) : null;
    var whole = document.createElement("span");
    whole.className = "whole";
    number.parentNode.replaceChild(whole, number);
    whole.appendChild(number);
    if (rest) {
      keepNumber(rest);
    }
  }

  function readable(node) {
    return node.parentElement && !node.parentElement.closest(SKIP);
  }

  function bind(node) {
    var text = RULES.reduce(function (words, rule) {
      return words.replace(rule[0], rule[1]);
    }, node.data);
    if (text !== node.data) {
      node.data = text;
    }
  }

  // Tout se lit d'abord, tout s'écrit ensuite : lire l'aspect entre deux retouches ferait recalculer
  // la page à chaque numéro, long sur un planning rempli.
  function bindNodes(nodes) {
    var texts = nodes.filter(readable);
    var numbers = texts.filter(breakable);
    texts.forEach(bind);
    numbers.forEach(keepNumber);
  }

  function bindAll(root) {
    if (root.nodeType === Node.TEXT_NODE) {
      bindNodes([root]);
      return;
    }
    if (root.nodeType !== Node.ELEMENT_NODE || root.closest(SKIP)) {
      return;
    }
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    var nodes = [];
    while (walker.nextNode()) {
      if (/\S/.test(walker.currentNode.data)) {
        nodes.push(walker.currentNode);
      }
    }
    bindNodes(nodes);
  }

  bindAll(document.body);
  // Ce qu'HTMX ou un script ajoute ensuite ; « data », seul changé ici, n'est pas observé.
  new MutationObserver(function (changes) {
    changes.forEach(function (change) {
      change.addedNodes.forEach(function (node) {
        if (node.isConnected) {
          bindAll(node);
        }
      });
    });
  }).observe(document.body, { childList: true, subtree: true });
})();
