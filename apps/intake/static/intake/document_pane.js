// Le bon à droite des champs ou de sa fiche dès 1280 px (N-G8, N-G13 ; liste t1 n° 7 et 13) : le
// cadre du PDF, ou ses photos l'une sous l'autre, ne sont créés qu'à cette largeur ; rien n'est
// téléchargé au téléphone tant qu'on n'ouvre pas « Voir le bon ». Même condition que la feuille de
// style (site.css, « Le bon à droite »).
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

// Au téléphone et à la tablette, le PDF en haut du formulaire (R02-1), chargé à l'ouverture, si le
// navigateur sait le montrer dans une page (l'iPhone oui, sa première page ; Android non).
document.querySelectorAll("[data-bon-view]").forEach((view) => {
  if (!navigator.pdfViewerEnabled) {
    return;
  }
  const page = view.querySelector(".bon-view-page");
  const load = () => {
    if (view.open && !wide.matches && !page.hasChildNodes()) {
      const frame = document.createElement("iframe");
      frame.title = view.dataset.title;
      frame.src = view.dataset.src + PDF_VIEW;
      page.append(frame);
    }
  };
  page.replaceChildren();
  view.hidden = false;
  view.addEventListener("toggle", load);
  wide.addEventListener("change", load);
  load();
});

// « Voir le bon » reste en haut de l'écran pendant la saisie : le champ où l'on écrit et son nom ne
// restent jamais dessous, même quand le clavier du téléphone déplace la page.
const held = document.querySelector(".bon-view");
if (held) {
  const LABEL = 40;
  const uncover = () => {
    const field = document.activeElement;
    const { height, bottom } = held.getBoundingClientRect();
    if (!height || !field.matches("input, select, textarea") || !held.parentElement.contains(field)) {
      return;
    }
    const under = bottom + LABEL - field.getBoundingClientRect().top;
    if (under > 0) {
      window.scrollBy(0, -under);
    }
  };
  held.parentElement.addEventListener("focusin", () => window.setTimeout(uncover, 300));
  window.visualViewport?.addEventListener("resize", uncover);
}
