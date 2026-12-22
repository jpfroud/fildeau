// Le bon à droite des champs ou de sa fiche dès 1280 px (N-G8, N-G13 ; liste t1 n° 7 et 13) : le
// cadre du PDF, ou la photo, n'est créé qu'à cette largeur ; rien n'est téléchargé au téléphone.
const wide = window.matchMedia("(min-width: 80rem)");

const show = () => {
  if (!wide.matches) {
    return;
  }
  document.querySelectorAll("[data-document-pane]:empty").forEach((pane) => {
    const pdf = pane.dataset.kind === "pdf";
    const view = document.createElement(pdf ? "iframe" : "img");
    if (pdf) {
      view.title = pane.dataset.title;
    } else {
      view.alt = pane.dataset.title;
    }
    view.src = pane.dataset.src;
    pane.append(view);
  });
};

show();
wide.addEventListener("change", show);
