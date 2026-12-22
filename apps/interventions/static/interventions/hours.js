// Heures d'un jour (recettes R10-6 et R10-7) : sous le début et la fin, la durée qui sera
// enregistrée se lit pendant la saisie (« 46 min ») ; une plage qui dépasse des deux côtés la pause de
// midi de l'entreprise la dit (« Pause de 12:00 à 13:00 comprise ») et coche d'avance « Retirer la
// pause », une seule fois, tant que la personne n'y a pas touché. Le serveur refait le calcul.
(() => {
  const toMinutes = (value) => {
    const found = /^(\d{1,2}):(\d{2})/.exec(value || "");
    return found ? Number(found[1]) * 60 + Number(found[2]) : null;
  };
  const label = (total) => {
    const hours = Math.floor(total / 60);
    const rest = total % 60;
    if (!hours) {
      return `${rest} min`;
    }
    return rest ? `${hours} h ${String(rest).padStart(2, "0")}` : `${hours} h`;
  };
  const weekday = (box) => {
    const day = box.querySelector('[name="day"]');
    const value = day ? day.value : box.dataset.hoursDay;
    const found = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "");
    if (!found) {
      return null;
    }
    const date = new Date(Number(found[1]), Number(found[2]) - 1, Number(found[3]));
    return String((date.getDay() + 6) % 7);
  };
  const duration = (box) => {
    const hours = box.querySelector('[name$="duration_h"]');
    const minutes = box.querySelector('[name$="duration_min"]');
    if (!hours || !minutes || (!hours.value.trim() && !minutes.value.trim())) {
      return null;
    }
    const total =
      Math.round(Number(hours.value.trim().replace(",", ".") || 0) * 60) +
      Number(minutes.value.trim() || 0);
    return Number.isFinite(total) && total > 0 ? total : null;
  };
  const update = (box) => {
    const start = toMinutes(box.querySelector('[name="start_time"], [name="hours_start"]')?.value);
    const end = toMinutes(box.querySelector('[name="end_time"], [name="hours_end"]')?.value);
    const pause = box.querySelector("[data-break]");
    const check = box.querySelector('[name="remove_break"], [name="hours_break"]');
    let removed = 0;
    if (pause && check) {
      const range = JSON.parse(pause.dataset.break || "{}")[weekday(box)];
      const covered =
        range && start !== null && end !== null &&
        start < toMinutes(range[0]) && end > toMinutes(range[1]);
      if (covered) {
        pause.querySelector("[data-break-text]").textContent =
          `Pause de ${range[0]} à ${range[1]} comprise`;
        pause.querySelector("[data-break-length]").textContent = range[2];
        if (pause.hidden && pause.dataset.breakAuto === "1") {
          check.checked = true;
          pause.dataset.breakAuto = "0";
        }
        removed = check.checked ? toMinutes(range[1]) - toMinutes(range[0]) : 0;
      }
      pause.hidden = !covered;
    }
    const total = box.querySelector("[data-hours-total]");
    if (total) {
      const minutes = start !== null && end !== null && end > start ? end - start - removed : duration(box);
      total.textContent = minutes ? `Durée à enregistrer : ${label(minutes)}` : "";
    }
  };
  const refresh = (event) => {
    const box = event.target.closest && event.target.closest("[data-hours-box]");
    if (box) {
      update(box);
    }
  };
  const all = () => document.querySelectorAll("[data-hours-box]").forEach(update);
  document.addEventListener("input", refresh);
  document.addEventListener("change", refresh);
  document.addEventListener("DOMContentLoaded", all);
  document.addEventListener("htmx:afterSettle", all);
})();
