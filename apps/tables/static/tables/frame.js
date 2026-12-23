"use strict";
// Tableaux du bureau (recette R37-6 et R55-7, D-786) : dès 1024 px, un tableau plus large que son
// cadre le dit au-dessus (« Glissez le tableau : 8 colonnes de plus ») et par une ombre au bord
// droit, qui cache d'un seul coup une colonne étroite coupée. Sans script, le tableau défile de même.
(() => {
  const wide = window.matchMedia("(min-width: 64rem)");

  const update = (view) => {
    const frame = view.querySelector(".tbl-frame");
    const note = view.previousElementSibling;
    if (!frame || !note || !note.classList.contains("tbl-more")) return;
    let hidden = 0;
    let cut = 0;
    const atEnd = frame.scrollLeft + frame.clientWidth >= frame.scrollWidth - 1;
    if (wide.matches && !atEnd) {
      // L'ombre prend de 3 à 4rem : une colonne coupée dans cette marge est cachée en entier ; une
      // plus large reste visible, coupée sous l'ombre, sans grand vide à droite (recette R55-7,
      // suite), et la phrase au-dessus suffit. Au bout du tableau, plus rien n'est caché.
      const rem = parseFloat(window.getComputedStyle(document.documentElement).fontSize) || 16;
      const edge = frame.getBoundingClientRect().left + frame.clientLeft + frame.clientWidth;
      let full = 0;
      for (const head of frame.querySelectorAll("thead th")) {
        const right = head.getBoundingClientRect().right;
        if (right > edge - 3 * rem) hidden += 1;
        else full = Math.max(full, right);
      }
      if (hidden && full) cut = Math.min(4 * rem, Math.max(0, edge - full));
      // L'ombre s'arrête avant la barre de défilement verticale du cadre, qui reste visible.
      view.style.setProperty("--tbl-bar", `${Math.round(frame.getBoundingClientRect().right - edge)}px`);
    }
    view.classList.toggle("tbl-view--more", hidden > 0);
    view.style.setProperty("--tbl-cut", `${Math.round(cut)}px`);
    note.hidden = hidden === 0;
    note.textContent = `Glissez le tableau : ${hidden} colonne${hidden > 1 ? "s" : ""} de plus`;
  };

  let queued = false;
  const all = () => {
    queued = false;
    document.querySelectorAll(".tbl-view").forEach(update);
  };
  const later = () => {
    if (queued) return;
    queued = true;
    window.requestAnimationFrame(all);
  };
  const scrolled = (event) => {
    if (event.target instanceof Element && event.target.classList.contains("tbl-frame")) later();
  };
  document.addEventListener("scroll", scrolled, { capture: true, passive: true });
  window.addEventListener("resize", later);
  wide.addEventListener("change", later);
  document.addEventListener("htmx:afterSettle", later);
  if (document.fonts) document.fonts.ready.then(later);
  later();
})();
