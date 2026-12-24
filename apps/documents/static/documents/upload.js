// Ajout de documents (lot F8, FR-004) : additionne la taille des fichiers choisis et rend le
// bouton inactif au-delà de 200 Mo, ou dès qu'un fichier dépasse sa limite (constat R52-1 :
// une vidéo de 50 Mo au plus, un autre fichier de 20 Mo au plus), avec un message, avant tout
// envoi. Les phrases sont celles du serveur, écrites dans le formulaire (constat R52-3) : elles
// disent aussi quoi faire. Le serveur refait le contrôle ; sans ce script, le formulaire marche
// pareil (refus clair après l'envoi).
(function () {
  "use strict";
  var form = document.querySelector("form[data-max-total]");
  if (!form) {
    return;
  }
  var input = form.querySelector('input[type="file"]');
  var total = document.getElementById("upload-total");
  var button = form.querySelector('button[type="submit"]');
  var limit = Number(form.getAttribute("data-max-total"));
  var maxVideo = Number(form.getAttribute("data-max-video")) || 0;
  var maxFile = Number(form.getAttribute("data-max-file")) || 0;
  if (!input || !total || !button || !limit) {
    return;
  }
  // « 340 Ko », « 2,4 Mo » : comme le filtre file_size des pages (R52-7, D-697).
  function fileSize(bytes) {
    var kilobytes = Math.max(Math.round(bytes / 1024), 1);
    if (kilobytes < 1000) {
      return kilobytes + "\u00a0Ko";
    }
    return (bytes / (1024 * 1024)).toLocaleString("fr-CH", { maximumFractionDigits: 1 }) + "\u00a0Mo";
  }
  function refused(file) {
    if (/\.xls$/i.test(file.name)) { // ancien Excel : dit au choix, pas après l'envoi (T2c-5)
      return (form.getAttribute("data-old-excel") || "").replace("{name}", function () {
        return file.name;
      });
    }
    return tooLarge(file);
  }
  // Un fichier dont le navigateur ne dit pas le type garde la limite la plus haute : le
  // serveur, qui lit le fichier, tranche.
  function tooLarge(file) {
    var video = /^video\//.test(file.type) || /\.(mp4|mov)$/i.test(file.name);
    var most = video || !file.type ? maxVideo : maxFile;
    if (!most || file.size <= most) {
      return "";
    }
    var words = form.getAttribute(video ? "data-too-large-video" : "data-too-large-file");
    return (words || "Le fichier « {name} » est trop lourd.").replace("{name}", function () {
      return file.name; // nom tel quel, « $& » compris
    });
  }
  function update() {
    var sum = 0;
    var heavy = "";
    for (var i = 0; i < input.files.length; i += 1) {
      sum += input.files[i].size;
      heavy = heavy || refused(input.files[i]);
    }
    if (!input.files.length) {
      total.hidden = true;
      button.disabled = false;
      return;
    }
    var count = input.files.length;
    var chosen = count + (count > 1 ? " fichiers choisis, " : " fichier choisi, ") + fileSize(sum);
    if (heavy) {
      total.textContent = chosen + ". " + heavy;
      total.classList.add("upload-total--over");
      button.disabled = true;
    } else if (sum > limit) {
      total.textContent = chosen + ". " + (form.getAttribute("data-too-large-total") || "Envoi trop lourd.");
      total.classList.add("upload-total--over");
      button.disabled = true;
    } else {
      total.textContent = chosen + ".";
      total.classList.remove("upload-total--over");
      button.disabled = false;
    }
    total.hidden = false;
  }
  input.addEventListener("change", update);
  update();
})();
