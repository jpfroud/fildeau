/* « Ajouter un employé » (E-G11, D-427) et « Ajouter un sous-traitant » (P50-10) : l'identifiant suit
   le prénom et le nom tant qu'on ne l'a pas écrit soi-même. Le serveur propose le même quand le champ
   arrive vide (propose_username). */
(function () {
  "use strict";

  var username = document.querySelector("[data-username-from]");
  if (!username) {
    return;
  }
  var names = username.dataset.usernameFrom.split(" ").map(function (id) {
    return document.getElementById(id);
  }).filter(Boolean);

  function plain(input) {
    return input.value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
      .replace(/œ/g, "oe").replace(/æ/g, "ae").replace(/ø/g, "o")
      .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  }

  function proposal() {
    return names.map(plain).filter(Boolean).join(".");
  }

  var shown = proposal();
  names.forEach(function (input) {
    input.addEventListener("input", function () {
      var followed = username.value === shown;
      shown = proposal();
      if (followed) {
        username.value = shown;
      }
    });
  });
}());
