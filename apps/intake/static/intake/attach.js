// « Rattacher à une intervention » (N-B2, décision 27) : le bouton dit le numéro choisi,
// « Rattacher à 2026-0312 ». Sans script, il dit « Rattacher le bon ».
document.addEventListener("change", (event) => {
  const choice = event.target.closest("input[name='demande']");
  const button = document.querySelector("[data-attach-button]");
  if (choice && button) {
    button.textContent = `Rattacher à ${choice.value}`;
  }
});
