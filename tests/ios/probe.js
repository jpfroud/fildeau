// Sonde de la passe d'affichage au téléphone (D-350) : chargée dans chaque page par le relais de
// tests/ios/safari.py, dans le vrai Safari d'iOS (simulateur d'Xcode). Elle demande au relais quoi
// faire (aller à une adresse, se connecter, mesurer), mesure la page dans le moteur d'iOS, puis
// demande les captures de l'écran : le haut, le titre, le milieu écran par écran, le bas. Même
// origine que l'application : la CSP (« script-src 'self' », « connect-src 'self' ») l'accepte
// sans changement.
(() => {
  'use strict';
  if (window.__iosProbe) return;
  window.__iosProbe = true;

  const post = (path, body) => fetch(path, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body),
    cache: 'no-store',
    credentials: 'same-origin',
  }).then((response) => response.json());
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const frames = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const settle = async () => {
    try { await document.fonts.ready; } catch (error) { /* polices du système */ }
    await frames();
    await sleep(250);
  };

  const css = (el) => getComputedStyle(el);
  const shown = (el) => {
    const s = css(el);
    if (s.display === 'none' || s.visibility === 'hidden' || Number(s.opacity) === 0) return false;
    // Contenu d'un <details> fermé (content-visibility: hidden) : non peint, mais avec des
    // boîtes ; sans ce test, les filtres repliés du Suivi passaient pour des superpositions.
    if (el.checkVisibility && !el.checkVisibility()) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const path = (el) => {
    const parts = [];
    for (let e = el; e && e !== document.body && parts.length < 3; e = e.parentElement) {
      let p = e.tagName.toLowerCase();
      if (e.id) p += '#' + e.id;
      else if (e.classList.length) p += '.' + [...e.classList].slice(0, 2).join('.');
      parts.unshift(p);
    }
    return parts.join('>');
  };
  const text = (el) => ((el.innerText || el.value || el.getAttribute('aria-label') || el.title || '')
    .trim().replace(/\s+/g, ' ')).slice(0, 40);
  const px = (value) => parseFloat(value) || 0;
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)];
  };

  // Ce que l'écran donne à la page : tailles, zones sûres (encoche, barre d'accueil), mode.
  const environment = () => {
    const probe = document.createElement('div');
    probe.style.cssText = 'position:fixed;left:0;top:0;visibility:hidden;pointer-events:none;' +
      'padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left)';
    document.body.appendChild(probe);
    const s = css(probe);
    const insets = [s.paddingTop, s.paddingRight, s.paddingBottom, s.paddingLeft].map(px);
    probe.remove();
    return {
      ua: navigator.userAgent,
      inner: [innerWidth, innerHeight],
      client: [document.documentElement.clientWidth, document.documentElement.clientHeight],
      visual: window.visualViewport ? [Math.round(visualViewport.width), Math.round(visualViewport.height)] : null,
      screen: [screen.width, screen.height],
      dpr: devicePixelRatio,
      insets,
      standalone: matchMedia('(display-mode: standalone)').matches,
      fieldSizing: CSS.supports('field-sizing', 'content'),
      popover: Object.prototype.hasOwnProperty.call(HTMLElement.prototype, 'popover'),
      lang: navigator.language,
    };
  };

  const measure = () => {
    const doc = document.documentElement;
    const vw = doc.clientWidth, vh = window.innerHeight;
    const out = {sw: Math.max(doc.scrollWidth, document.body.scrollWidth), vw, vh,
      height: doc.scrollHeight, h1: '',
      wide: [], cut: [], small: [], inputs: [], under: [], overlap: [], broken: [],
      spill: [], misaligned: [], orphans: [], stuck: [], controls: [], tabs: [], header: null,
      filters: null};
    const h1 = document.querySelector('h1');
    if (h1) out.h1 = text(h1);
    const scroller = (el) => {
      for (let p = el.parentElement; p && p !== document.body && p !== doc; p = p.parentElement) {
        if (/(auto|scroll|hidden|clip)/.test(css(p).overflowX)) return true;
      }
      return false;
    };
    // Textes pour lecteurs d'écran seulement (1 px, rognés) et lien d'évitement : hors contrôle.
    const spoken = (el) => {
      if (el.closest('.visually-hidden, .sr-only, a.skip')) return true;
      const r = el.getBoundingClientRect();
      return r.width <= 2 || r.height <= 2;
    };
    const all = [...document.body.querySelectorAll('*')]
      .filter((el) => !el.closest('svg') || el.tagName === 'svg');
    const visible = all.filter((el) => shown(el) && !spoken(el));

    // 1. Débordement de côté : éléments qui sortent de l'écran sans être dans un défileur.
    const wide = new Set(visible.filter((el) => el.getBoundingClientRect().right > vw + 1
      && !scroller(el) && css(el).position !== 'fixed'));
    for (const el of wide) {
      if (!wide.has(el.parentElement)) {
        out.wide.push(`${path(el)} «${text(el)}» →${Math.round(el.getBoundingClientRect().right)}`);
      }
    }
    // 2. Texte coupé sans points de suspension voulus.
    for (const el of visible) {
      const direct = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
      if (!direct) continue;
      const s = css(el);
      if (s.webkitLineClamp && s.webkitLineClamp !== 'none') continue;
      const hx = /(hidden|clip)/.test(s.overflowX) && el.scrollWidth > el.clientWidth + 1;
      const hy = /(hidden|clip)/.test(s.overflowY) && el.scrollHeight > el.clientHeight + 2;
      if ((hx && s.textOverflow !== 'ellipsis') || hy) {
        out.cut.push(`${path(el)} «${text(el)}» ${hx ? 'x' : ''}${hy ? 'y' : ''}`);
      }
    }
    // 3. Zones tactiles de moins de 44 px (liens dans une phrase exceptés).
    const targets = visible.filter((el) => el.matches(
      'a[href], button, select, textarea, summary, [role=button], label:has(> input[type=radio]), ' +
      'label:has(> input[type=checkbox]), input:not([type=hidden]):not([type=radio]):not([type=checkbox])'));
    for (const el of targets) {
      if (el.tagName === 'A') {
        const parent = el.parentElement;
        const own = (el.innerText || '').trim().length;
        if (parent && /^(P|LI|SPAN|SMALL|TD)$/.test(parent.tagName)
            && (parent.innerText || '').trim().length > own + 12) continue;
      }
      const r = el.getBoundingClientRect();
      if (r.width < 44 || r.height < 44) {
        out.small.push(`${path(el)} «${text(el)}» ${Math.round(r.width)}×${Math.round(r.height)}`);
      }
    }
    // 4. Champs à moins de 16 px : Safari zoome au toucher.
    const fields = visible.filter((e) => e.matches('select, textarea, input:not([type=hidden])'
      + ':not([type=checkbox]):not([type=radio]):not([type=submit]):not([type=button])'
      + ':not([type=file]):not([type=range]):not([type=color]):not([type=image]):not([type=reset])'));
    for (const el of fields) {
      const size = px(css(el).fontSize);
      if (size < 16) out.inputs.push(`${path(el)} ${el.type || el.tagName.toLowerCase()} ${size}px`);
    }
    // 5. Contenu sous l'en-tête (en haut) ou sous la barre du bas (tout en bas de la page).
    const bars = visible.filter((el) => /(fixed|sticky)/.test(css(el).position))
      .map((el) => [el, el.getBoundingClientRect()]);
    const tops = bars.filter(([, r]) => r.top <= 1 && r.height < vh / 3 && r.width > vw / 2).map(([el]) => el);
    const bottoms = bars.filter(([, r]) => r.bottom >= vh - 1 && r.height < vh / 3 && r.width > vw / 2)
      .map(([el]) => el);
    const leaves = visible.filter((el) => !el.children.length || el.matches('a, button, input, select, textarea, img'));
    const content = (el) => !bars.some(([b]) => b.contains(el));
    const hit = (a, b) => a.left < b.right - 1 && a.right > b.left + 1 && a.top < b.bottom - 1 && a.bottom > b.top + 1;
    const saveY = window.scrollY;
    window.scrollTo(0, 0);
    for (const bar of tops) {
      const br = bar.getBoundingClientRect();
      for (const el of leaves) {
        if (content(el) && hit(el.getBoundingClientRect(), br)) out.under.push(`haut ${path(bar)} cache ${path(el)} «${text(el)}»`);
      }
    }
    window.scrollTo(0, doc.scrollHeight);
    for (const bar of bottoms) {
      const br = bar.getBoundingClientRect();
      for (const el of leaves) {
        if (content(el) && hit(el.getBoundingClientRect(), br)) out.under.push(`bas ${path(bar)} cache ${path(el)} «${text(el)}»`);
      }
    }
    window.scrollTo(0, saveY);
    // 6. Textes qui se chevauchent, chaque boîte rognée par les ancêtres qui coupent leur contenu ;
    // 7. mots coupés au milieu (lettres seulement : noms de fichiers et numéros exclus).
    const clipOf = (el) => {
      let clip = {left: -1e9, top: -1e9, right: 1e9, bottom: 1e9};
      for (let p = el; p && p !== document.body && p !== doc; p = p.parentElement) {
        const s = css(p);
        if (s.overflowX !== 'visible' || s.overflowY !== 'visible') {
          const r = p.getBoundingClientRect();
          clip = {left: Math.max(clip.left, r.left), top: Math.max(clip.top, r.top),
            right: Math.min(clip.right, r.right), bottom: Math.min(clip.bottom, r.bottom)};
        }
      }
      return clip;
    };
    const clipped = (r, c) => {
      const b = {left: Math.max(r.left, c.left), top: Math.max(r.top, c.top),
        right: Math.min(r.right, c.right), bottom: Math.min(r.bottom, c.bottom)};
      b.width = b.right - b.left;
      b.height = b.bottom - b.top;
      return b;
    };
    const boxes = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const parent = n.parentElement;
      if (!n.textContent.trim() || !parent || !shown(parent) || spoken(parent) || !content(parent)) continue;
      if (parent.closest('script, style, template, [hidden]')) continue;
      const range = document.createRange();
      range.selectNodeContents(n);
      const clip = clipOf(parent);
      for (const r0 of range.getClientRects()) {
        const r = clipped(r0, clip);
        if (r.width > 2 && r.height > 2) boxes.push([n, r]);
      }
      if (out.broken.length < 12) {
        const words = /[A-Za-zÀ-ÖØ-öø-ÿ’']{4,}/g;
        for (let m = words.exec(n.textContent); m; m = words.exec(n.textContent)) {
          const w = document.createRange();
          w.setStart(n, m.index);
          w.setEnd(n, m.index + m[0].length);
          const lines = new Set([...w.getClientRects()].filter((r) => r.width > 1).map((r) => Math.round(r.top)));
          if (lines.size > 1) out.broken.push(`${path(parent)} «${m[0]}»`);
        }
      }
      if (boxes.length > 1500) break;
    }
    for (let i = 0; i < boxes.length && out.overlap.length < 6; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const [na, a] = boxes[i], [nb, b] = boxes[j];
        if (na === nb) continue;
        const w = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        const h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (w > 3 && h > 0.4 * Math.min(a.height, b.height)) {
          out.overlap.push(`${path(na.parentElement)} × ${path(nb.parentElement)} «${na.textContent.trim().slice(0, 25)}» × «${nb.textContent.trim().slice(0, 25)}»`);
          break;
        }
      }
    }

    // 8. Champs qui sortent de leur cadre : iOS impose « content-box » aux champs natifs (date,
    //    heure, menus déroulants) tant que leur apparence reste celle du système.
    const frame = (el) => {
      for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
        const s = css(p);
        if (px(s.borderRightWidth) > 0 || s.backgroundColor !== 'rgba(0, 0, 0, 0)'
            || s.backgroundImage !== 'none' || /(hidden|clip|auto|scroll)/.test(s.overflowX)) return p;
      }
      return null;
    };
    for (const el of fields) {
      const r = el.getBoundingClientRect(), s = css(el);
      const parent = el.parentElement, pr = parent.getBoundingClientRect(), ps = css(parent);
      const overParent = Math.round(r.right - (pr.right - px(ps.paddingRight) - px(ps.borderRightWidth)));
      const f = frame(el);
      const overFrame = f ? Math.round(r.right - (f.getBoundingClientRect().right - px(css(f).borderRightWidth))) : 0;
      const kind = el.tagName === 'INPUT' ? el.type : el.tagName.toLowerCase();
      if (out.controls.length < 40) {
        out.controls.push({kind, path: path(el), w: Math.round(r.width), h: Math.round(r.height),
          box: s.boxSizing, look: s.webkitAppearance || s.appearance, fs: px(s.fontSize),
          over: overParent, overFrame});
      }
      if (overParent > 1 || overFrame > 1 || r.right > vw + 1) {
        out.spill.push(`${path(el)} ${kind} +${Math.max(overParent, overFrame)}px`);
      }
    }
    // 9. Champs côte à côte à des hauteurs différentes (une aide sous un seul des libellés).
    const wrappers = [...new Set(fields.map((el) => el.closest('.field') || el.parentElement))];
    for (let i = 0; i < wrappers.length; i++) {
      for (let j = i + 1; j < wrappers.length; j++) {
        const a = wrappers[i], b = wrappers[j];
        if (a.parentElement !== b.parentElement || a.contains(b) || b.contains(a)) continue;
        const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
        if (Math.abs(ra.top - rb.top) > 4 || !(ra.right <= rb.left + 1 || rb.right <= ra.left + 1)) continue;
        const pick = 'input:not([type=hidden]):not([type=radio]):not([type=checkbox]), select, textarea';
        const ca = a.querySelector(pick), cb = b.querySelector(pick);
        if (!ca || !cb) continue;
        const dy = cb.getBoundingClientRect().top - ca.getBoundingClientRect().top;
        if (Math.abs(dy) > 2) out.misaligned.push(`${path(ca)} / ${path(cb)} ${Math.round(dy)}px`);
      }
    }
    // 10. Choix ronds ou cases : un seul choix seul sur la dernière ligne.
    const choice = 'input[type=radio], input[type=checkbox]';
    for (const group of visible) {
      const kids = [...group.children].filter(shown);
      if (kids.length < 2 || !kids.every((k) => k.querySelectorAll(choice).length === 1)) continue;
      const rows = new Map();
      for (const k of kids) {
        const top = Math.round(k.getBoundingClientRect().top);
        rows.set(top, (rows.get(top) || 0) + 1);
      }
      const sizes = [...rows.values()];
      if (sizes.length >= 2 && sizes[sizes.length - 1] === 1 && sizes[0] >= 2) {
        out.orphans.push(`${path(group)} «${text(kids[kids.length - 1])}» seul sur sa ligne`);
      }
    }
    // 11. Textes collés : une aide collée au champ qui la suit ; un libellé collé au texte du dessus.
    const before = (el) => {
      for (let e = el; e && e !== document.body; e = e.parentElement) {
        for (let p = e.previousElementSibling; p; p = p.previousElementSibling) {
          if (shown(p) && !spoken(p)) return p;
        }
      }
      return null;
    };
    // Bas du contenu d'un bloc, sans sa marge intérieure ni celles de ses enfants (une rangée de
    // champs, un résumé de details) : la boîte de ce qu'il contient.
    const contentBottom = (el) => {
      const range = document.createRange();
      range.selectNodeContents(el);
      const rect = range.getBoundingClientRect();
      return rect.height ? rect.bottom : el.getBoundingClientRect().bottom;
    };
    const across = (a, b) => {
      const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
      return ra.left < rb.right && rb.left < ra.right;
    };
    // Ce qui est juste dessous à l'écran (l'ordre visuel peut différer de celui du code).
    const below = (el) => {
      const r = el.getBoundingClientRect();
      for (let e = el; e && e.parentElement && e !== document.body; e = e.parentElement) {
        let best = null, top = Infinity;
        for (const s of e.parentElement.children) {
          if (s === e || s.contains(el) || !shown(s) || spoken(s)) continue;
          const sr = s.getBoundingClientRect();
          if (sr.top >= r.top + 1 && sr.left < r.right && sr.right > r.left && sr.top < top) {
            best = s;
            top = sr.top;
          }
        }
        if (best) return best;
      }
      return null;
    };
    for (const help of visible.filter((el) => el.matches('.helptext, .hint, .field small'))) {
      const next = below(help);
      if (!next) continue;
      const gap = next.getBoundingClientRect().top - help.getBoundingClientRect().bottom;
      if (gap < 3) out.stuck.push(`${path(help)} → ${path(next)} ${Math.round(gap)}px`);
    }
    for (const label of visible.filter((el) => el.matches('.field > label, .field legend, fieldset > legend'))) {
      const start = label.closest('.field') || label.closest('fieldset') || label;
      const prev = before(start);
      if (!prev || prev.contains(label) || !across(prev, label)) continue;  // côte à côte
      const gap = label.getBoundingClientRect().top - contentBottom(prev);
      if (gap > -50 && gap < 4) out.stuck.push(`${path(prev)} ↓ ${path(label)} ${Math.round(gap)}px`);
    }
    // 12. En-tête : boîtes du ☰, du logo, de la loupe et de la cloche (la loupe et la cloche sont
    //     dans la barre du haut, hors de l'en-tête), et la traînée lumineuse (::after) : sa
    //     hauteur et son haut, à comparer au bas des icônes.
    const header = document.querySelector('.site-header');
    if (header && shown(header)) {
      const parts = {};
      for (const [name, sel] of [['menu', '.menu-button'], ['icon', '.menu-icon'], ['brand', '.brand'],
        ['logo', '.brand-logo'], ['search', '.search-link'], ['bell', '.bell'],
        ['account', '.account-chip']]) {
        const el = [...document.querySelectorAll(sel)].find(shown);
        if (el) parts[name] = box(el);
      }
      parts.header = box(header);
      const streak = getComputedStyle(header, '::after');
      if (streak.content !== 'none' && streak.display !== 'none') {
        const bottom = header.getBoundingClientRect().bottom - px(streak.bottom);
        parts.streak = [Math.round(bottom - px(streak.height)), Math.round(px(streak.height))];
      }
      out.header = parts;
    }
    // 13. Barres d'onglets : nombre de lignes et écart au bord droit du contenu.
    for (const nav of visible.filter((el) => el.matches('nav.tabs, nav.segmented, nav.filter-links, .section-tabs'))) {
      if (out.tabs.length >= 4) break;
      const links = [...nav.querySelectorAll('a, button')].filter(shown);
      if (links.length < 2) continue;
      const rows = new Set(links.map((a) => Math.round(a.getBoundingClientRect().top))).size;
      const holder = nav.parentElement, hr = holder.getBoundingClientRect(), hs = css(holder);
      const right = Math.round(hr.right - px(hs.paddingRight) - nav.getBoundingClientRect().right);
      out.tabs.push({path: path(nav), links: links.length, rows, right, box: box(nav)});
    }
    // 14. Filtres : part du premier écran prise par un formulaire de recherche ouvert.
    const filters = visible.filter((el) => el.matches('main form[method=get], main form:not([method])')
      && el.querySelectorAll('input:not([type=hidden]), select').length >= 3);
    if (filters.length) {
      const r = filters[0].getBoundingClientRect();
      out.filters = {path: path(filters[0]), bottom: Math.round(r.bottom + window.scrollY), screen: vh};
    }
    for (const k of ['wide', 'cut', 'small', 'inputs', 'under', 'overlap', 'broken', 'spill',
      'misaligned', 'orphans', 'stuck']) out[k] = [...new Set(out[k])].slice(0, 12);
    return out;
  };

  // Captures : le haut, le titre de la page juste sous la barre d'état (page défilée), le milieu
  // d'une page longue écran par écran (pas de 60 % de l'écran : ce que cachent les barres du bas
  // paraît en haut de la suivante ; huit au plus), le bas. Le relais prend l'écran entier par
  // `xcrun simctl io` pendant que la page attend.
  // Parcours pilotés par safaridriver (tests/ios/parcours.py) : la même mesure, à la demande,
  // après un geste (menu ouvert, clavier, sélecteur de date, formulaire en erreur).
  window.__iosMeasure = () => {
    const data = measure();
    data.env = environment();
    return data;
  };

  const shots = async (id) => {
    const total = document.documentElement.scrollHeight, height = innerHeight;
    const plan = [['haut', 0]];
    const h1 = document.querySelector('main h1, h1');
    if (h1 && total > height + 40) {
      plan.push(['titre', Math.max(0, h1.getBoundingClientRect().top + window.scrollY - 24)]);
    }
    const step = Math.max(240, Math.round(height * 0.6)), last = total - height;
    let y = (plan.length > 1 ? plan[1][1] : 0) + step;
    for (let n = 1; n <= 8 && y < last - step * 0.3; n++, y += step) plan.push([`milieu-${n}`, y]);
    if (total > height + 4) plan.push(['bas', total]);
    const taken = [];
    for (const [name, y] of plan) {
      window.scrollTo(0, y);
      await frames();
      await sleep(200);
      await post('/__ios/shot', {id, name, y: Math.round(window.scrollY)});
      taken.push(name);
    }
    window.scrollTo(0, 0);
    return taken;
  };

  // Connexion par fetch, sans envoyer le formulaire : Safari ne propose pas d'enregistrer le mot
  // de passe (sa feuille couvrirait les captures suivantes).
  const login = async (action) => {
    const form = document.querySelector('form input[name=password]')?.form;
    if (!form) return false;
    const data = new FormData(form);
    data.set('username', action.username);
    data.set('password', action.password);
    const response = await fetch(form.getAttribute('action') || location.pathname, {
      method: 'POST', body: new URLSearchParams(data), credentials: 'same-origin', redirect: 'follow',
    });
    location.replace(response.redirected ? response.url : '/');
    return true;
  };

  // Code du second facteur (sous-traitant fictif), envoyé comme le mot de passe.
  const code = async (action) => {
    const form = document.querySelector('form input[name=code]')?.form;
    if (!form) return false;
    const data = new FormData(form);
    data.set('code', action.code);
    const response = await fetch(form.getAttribute('action') || location.pathname, {
      method: 'POST', body: new URLSearchParams(data), credentials: 'same-origin', redirect: 'follow',
    });
    location.replace(response.redirected ? response.url : '/');
    return true;
  };

  // Échauffement, une fois, sur la page de reprise : la bulle d'aide de Safari (« Afficher les
  // signets… ») couvrait le bas des captures jusqu'au premier défilement d'une page longue.
  const warmUp = async () => {
    if (location.pathname !== '/__ios/resume' || sessionStorage.getItem('__iosWarm')) return;
    sessionStorage.setItem('__iosWarm', '1');
    for (const y of [400, document.documentElement.scrollHeight, 0]) {
      window.scrollTo(0, y);
      await frames();
      await sleep(900);
    }
    await post('/__ios/shot', {id: 'echauffement', name: 'echauffement'});
  };

  const run = async () => {
    await settle();
    await warmUp();
    let action = await post('/__ios/step', {href: location.href});
    for (let guard = 0; guard < 3; guard++) {
      if (action.do === 'go') {
        location.replace(action.url);
        return;
      }
      if (action.do === 'login') {
        if (await login(action)) return;
        action = await post('/__ios/step', {href: location.href, error: 'formulaire absent'});
        continue;
      }
      if (action.do === 'code') {
        if (await code(action)) return;
        action = await post('/__ios/step', {href: location.href, error: 'champ du code absent'});
        continue;
      }
      if (action.do === 'measure') {
        let data, error = '';
        try {
          data = measure();
          if (action.env) data.env = environment();
        } catch (failure) {
          error = String(failure && failure.stack || failure).slice(0, 400);
        }
        let taken = [];
        try {
          taken = await shots(action.id);
        } catch (failure) {
          error += ' ' + String(failure).slice(0, 200);
        }
        await post('/__ios/report', {id: action.id, href: location.href, data, error, shots: taken});
        action = await post('/__ios/step', {href: location.href});
        continue;
      }
      return;  // « done » ou « wait »
    }
  };

  if (document.readyState === 'complete') run();
  else addEventListener('load', run, {once: true});
})();
