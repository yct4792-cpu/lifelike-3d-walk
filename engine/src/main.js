/* The page: a list of scenes; tapping one opens the walk-in world. */
import {$, $$, esc, P, lang, setLang} from './util.js';
import {Walk} from './walk/walk.js';
import {SITES} from './sites/index.js';

let walk = null;
function list() {
  $('#view').innerHTML = Object.entries(SITES).map(([id, s]) =>
    `<button type="button" class="card" data-id="${esc(id)}"><b>${esc(P(s.title))}</b><small>${esc(P(s.when))}</small><span>🚶</span></button>`).join('')
    + `<details><summary>${esc(P(['素材来源', 'Credits']))}</summary><p style="white-space:pre-wrap;font-size:12px">${esc(window.CREDITS || '')}</p></details>`;
  $$('[data-id]').forEach(b => b.onclick = () => enter(b.dataset.id));
  $$('[data-lang]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.lang === lang())));
}
function enter(id) {
  if (walk) walk.destroy();
  const st = $('#stage'); st.hidden = false; st.classList.add('walking');
  walk = new Walk(SITES[id]); window.__walk = walk;
  walk.mount(st, {onClose: () => { walk = null; st.hidden = true; st.classList.remove('walking'); }});
  st.scrollIntoView({block: 'start'});
}
$$('[data-lang]').forEach(b => b.onclick = () => { setLang(b.dataset.lang); list(); });
window.enter = enter; window.SITE_IDS = Object.keys(SITES);
list();
