/* « Vos codes de secours » (R58-9, D-724) : les garder d'un geste, au lieu de recopier cent
   caractères. Le texte se fait ici, à partir de la liste affichée : le serveur ne renvoie jamais
   les codes une deuxième fois, et le fichier ne dit pas à qui ils sont. Sans ce fichier, les deux
   boutons restent cachés ; la liste se lit et s'imprime. */
(function () {
  "use strict";

  var list = document.getElementById("recovery-codes");
  var status = document.getElementById("recovery-codes-status");
  var kept = document.getElementById("codes-kept");
  if (!list || !status) {
    return;
  }

  function codes() {
    return Array.prototype.map.call(list.querySelectorAll("code"), function (code) {
      return code.textContent.trim();
    });
  }

  function say(text) {
    status.textContent = text;
  }

  // Marque d'ordre des octets en tête : sans elle, l'iPhone montre mal les accents d'un texte.
  function file() {
    var lines = [list.getAttribute("data-title"), ""].concat(codes(), "", list.getAttribute("data-advice"), "");
    return new File(["\ufeff" + lines.join("\r\n")], "codes-de-secours.txt", { type: "text/plain" });
  }

  function download(content) {
    var url = URL.createObjectURL(content);
    var link = document.createElement("a");
    link.href = url;
    link.download = content.name;
    link.hidden = true;
    document.body.appendChild(link);
    link.click();
    link.remove();
    // Le téléchargement est parti : l'adresse du texte en mémoire est rendue une minute après.
    window.setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 60000);
    say("Fichier téléchargé\u00a0: rangez-le dans un endroit sûr, hors du téléphone.");
  }

  function save() {
    var content = file();
    var data = { files: [content] };
    // iPhone et iPad (« standalone » n'existe que là) : l'application installée n'a pas de
    // téléchargements ; la feuille de partage propose « Enregistrer dans Fichiers ».
    if (!("standalone" in navigator) || typeof navigator.canShare !== "function" || !navigator.canShare(data)) {
      download(content);
      return;
    }
    navigator.share(data).then(function () {
      say("Rangez ce fichier dans un endroit sûr, hors du téléphone.");
    }, function (error) {
      if (error.name !== "AbortError") {  // feuille refermée : rien à dire
        download(content);
      }
    });
  }

  function copy() {
    navigator.clipboard.writeText(codes().join("\n")).then(function () {
      say("Codes copiés\u00a0: collez-les dans un endroit sûr, hors du téléphone.");
    }, function () {
      say("Copie impossible\u00a0: enregistrez-les dans un fichier, ou notez-les.");
    });
  }

  function offer(id, action) {
    var button = document.getElementById(id);
    button.hidden = false;
    button.addEventListener("click", action);
  }

  if (navigator.clipboard && window.isSecureContext) {
    offer("codes-copy", copy);
  }
  offer("codes-save", save);

  // La phrase du navigateur (« Veuillez cocher cette case… ») ne dit pas pourquoi.
  kept.addEventListener("invalid", function () {
    kept.setCustomValidity("Gardez d'abord vos codes, puis cochez cette case.");
  });
  kept.addEventListener("change", function () {
    kept.setCustomValidity("");
  });
})();
