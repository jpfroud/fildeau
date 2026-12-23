// « Plus de filtres » de « Suivi » au bureau (N-G11) : l'intervenant, le demandeur, l'adresse et la
// priorité se replient sous ce bouton, ouverts à l'affichage dès que l'un a une valeur. Au téléphone
// et à la tablette, tout est déjà sous « Filtrer » : le bouton y est caché (site.css, « filter-grid »).
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-more-filters]");
  if (!button) {
    return;
  }
  const region = document.getElementById(button.getAttribute("aria-controls"));
  const open = button.getAttribute("aria-expanded") !== "true";
  button.setAttribute("aria-expanded", String(open));
  region.classList.toggle("is-open", open);
});
