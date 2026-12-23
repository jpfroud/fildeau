// Colonne de droite du tableau de bord (recette R23-7, D-829) : toutes les urgentes et toutes les
// échéances tant qu'elles tiennent à côté du planning ; ce qui manque se dit : « et 2 autres ».
// Sans script, la feuille de style montre les premières lignes et le chevron « Voir tout ».
(() => {
  "use strict";
  const DESK = window.matchMedia("(min-width: 64rem)");

  function lists(side) {
    // Les échéances d'abord : la carte la plus grande, celle qui laissait un vide.
    return [...side.querySelectorAll("ul[data-fill]")]
      .reverse()
      .map((list) => {
        const rows = [...list.children];
        const base = rows.filter((row) => !row.matches(".dash-more, .dash-rest")).length;
        const others = list.parentElement.querySelector(".dash-others");
        return { list, rows, base, shown: base, total: Number(list.dataset.fill), others };
      });
  }

  function apply(group, counted) {
    group.rows.forEach((row, index) => row.classList.toggle("is-fit", index < group.shown));
    group.list.style.setProperty("--lines", String(group.shown));
    const left = group.total - group.shown;
    const all = group.list.closest(".card").querySelector(".see-all.dash-short-only");
    if (all) all.hidden = left <= 0;
    if (!group.others) return;
    group.others.hidden = !counted || left <= 0;
    group.others.textContent = `et ${left} ${left > 1 ? "autres" : "autre"}`;
  }

  function fill() {
    const planning = document.querySelector(".home-desk .dash-planning");
    const side = document.querySelector(".home-desk .dash-side");
    if (!planning || !side) return;
    side.classList.toggle("is-filled", DESK.matches);
    if (!DESK.matches) return;
    const groups = lists(side);
    for (const box of [planning, side]) box.classList.add("is-measured");
    const room = planning.getBoundingClientRect().height + 1;
    const fits = (counted) => {
      groups.forEach((group) => apply(group, counted));
      return side.getBoundingClientRect().height <= room;
    };
    let growing = groups;
    while (growing.length) {
      growing = growing.filter((group) => {
        if (group.shown >= group.rows.length) return false;
        group.shown += 1;
        if (fits(true)) return true;
        group.shown -= 1;
        return false;
      });
    }
    // Un écran bas n'a pas la place de l'écrire : le chevron « Voir tout » suffit.
    if (!fits(true)) fits(false);
    for (const box of [planning, side]) box.classList.remove("is-measured");
  }

  fill();
  document.fonts?.ready.then(fill);
  window.addEventListener("resize", fill);
  document.addEventListener("htmx:afterSettle", fill);
})();
