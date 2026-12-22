// « Pour » (D-688) : le travail choisi s'écrit sur la ligne. Touché, il referme la liste, et
// « Enregistrer la prise » revient sous le pouce ; au clavier, les flèches passent d'un choix à
// l'autre, la liste reste ouverte. Sans ce fichier, elle reste ouverte ; rien d'autre ne change.
(function () {
  "use strict";
  var box = document.querySelector("details.take-for");
  var line = box && box.querySelector("[data-take-for]");
  if (!line) return;
  var touched = false;

  box.addEventListener("pointerdown", function () { touched = true; });
  box.addEventListener("keydown", function () { touched = false; });
  box.addEventListener("change", function (event) {
    var choice = event.target.closest(".take-choice");
    if (choice) line.textContent = choice.querySelector(".take-choice-title").textContent;
  });
  // « click » et non « change » : toucher le travail déjà choisi referme aussi la liste.
  box.addEventListener("click", function (event) {
    if (!touched || event.target.type !== "radio") return;
    box.open = false;
    box.querySelector("summary").focus();
  });
})();
