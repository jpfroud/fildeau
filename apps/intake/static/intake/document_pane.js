// Le bon à droite des champs ou de sa fiche dès 1280 px (N-G8, N-G13 ; liste t1 n° 7 et 13) : le
// cadre du PDF, ou ses photos l'une sous l'autre, ne sont créés qu'à cette largeur ; rien n'est
// téléchargé au téléphone. Même condition que la feuille de style (site.css, « Le bon à droite »).
const wide = window.matchMedia("(min-width: 80rem) and (scripting: enabled)");
// Le PDF sur toute la largeur du cadre, sans la barre ni la colonne des pages (R01-9).
const PDF_VIEW = "#toolbar=0&navpanes=0&view=FitH";

const show = () => {
  if (!wide.matches) {
    return;
  }
  document.querySelectorAll("[data-document-pane]:empty").forEach((pane) => {
    const pdf = pane.dataset.kind === "pdf";
    const files = pane.dataset.src.split(" ");
    files.forEach((file, index) => {
      const view = document.createElement(pdf ? "iframe" : "img");
      if (pdf) {
        view.title = pane.dataset.title;
        view.src = file + PDF_VIEW;
      } else {
        view.alt = files.length > 1 ? `${pane.dataset.title}, photo ${index + 1}` : pane.dataset.title;
        view.src = file;
      }
      pane.append(view);
    });
  });
};

show();
wide.addEventListener("change", show);
