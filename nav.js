/* nav.js — renders the shared header + league pills, and drives the desktop
   side panel. Load it (synchronously) right after
       <div id="site-header"></div>
       <script>window.NAV = { page:'leagues', league:'overall', ticker:true };</script>
   page:   'leagues' | 'gwstats' | 'players' | 'rules'
   league: 'overall' | 'second' | 'mini'      (leagues pages only)
   ticker: render the live badge / updated time / GW picker slots
   The mini league is deliberately NOT in the main nav: it only appears once
   someone has opened its direct link (remembered for the browser session). */
(function () {
  const MINI_NAME = 'The next Badly drawn boy';
  const cfg  = window.NAV || {};
  const q    = new URLSearchParams(location.search);
  const here = location.pathname.split('/').pop() || 'index.html';
  const store = {
    get(k) { try { return sessionStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { sessionStorage.setItem(k, v); } catch (e) {} },
  };

  // Which league is the visitor "in"? Leagues + Gameweek-stats pages declare it;
  // Player stats / Rules inherit the last one so the tabs keep their context.
  let league = cfg.league || store.get('antifpl_league') || 'overall';
  if (q.get('from') === 'mini_league') league = 'mini';
  if (cfg.league || q.get('from') === 'mini_league') store.set('antifpl_league', league);
  if (league === 'mini') store.set('antifpl_mini', '1');
  const miniSeen = store.get('antifpl_mini') === '1';

  const LEAGUE_HREF = {
    leagues: { overall: 'index.html',      second: 'second_chance.html',            mini: 'mini_league.html' },
    gwstats: { overall: 'weekly_stats.html', second: 'weekly_stats.html?league=second', mini: 'mini_league_weekly_stats.html' },
  };
  const tabs = [
    { id: 'leagues', label: 'Leagues',        href: LEAGUE_HREF.leagues[league] },
    { id: 'gwstats', label: 'Gameweek stats', href: LEAGUE_HREF.gwstats[league] },
    { id: 'players', label: 'Player stats',   href: 'players.html' + (league === 'mini' ? '?from=mini_league' : '') },
    { id: 'rules',   label: 'Rules',          href: 'rules.html' },
  ];

  const host = document.getElementById('site-header');
  if (!host) return;
  host.innerHTML =
    '<div class="hdr-inner">' +
      '<a class="hdr-logo" href="index.html" aria-label="antifpl"><span class="b-a">anti</span><span class="b-f">fpl</span></a>' +
      '<nav class="nav-tabs">' +
        tabs.map(t => `<a class="nav-tab${t.id === cfg.page ? ' active' : ''}" href="${t.href}">${t.label}</a>`).join('') +
      '</nav>' +
      (cfg.ticker === false ? '' :
        '<div class="hdr-meta"><div id="live-badge-wrap"></div><div id="last-updated"></div>' +
        (cfg.picker === false ? '' : '<div id="gw-picker" class="gw-picker"></div>') + '</div>') +
    '</div>';

  // League pills live INSIDE the sticky header so they stay put while scrolling.
  if (LEAGUE_HREF[cfg.page]) {
    const href = LEAGUE_HREF[cfg.page];
    const pills = [
      { id: 'overall', label: 'Overall' },
      { id: 'second',  label: '2nd Chance' },
    ];
    if (miniSeen || league === 'mini') pills.push({ id: 'mini', label: MINI_NAME });
    const bar = document.createElement('div');
    bar.className = 'league-bar';
    bar.innerHTML = '<div class="league-pills">' +
      pills.map(p => `<a class="lg-pill${p.id === league ? ' active' : ''}" href="${href[p.id]}">${p.label}</a>`).join('') +
      '</div>';
    // Desktop: pills stay in the sticky header. Phones: sticky header is already
    // tall, so the pills scroll away with the page instead.
    const small = window.matchMedia('(max-width: 700px)');
    const place = () => {
      bar.classList.toggle('outside', small.matches);
      if (small.matches) host.insertAdjacentElement('afterend', bar); else host.appendChild(bar);
      if (host.offsetHeight) document.documentElement.style.setProperty('--hdr-h', host.offsetHeight + 'px');
    };
    place();
    small.addEventListener ? small.addEventListener('change', place) : small.addListener(place);
  }

  // Keep --hdr-h equal to the real (sticky) header height so sticky table
  // headers sit directly underneath it.
  const setH = () => document.documentElement.style.setProperty('--hdr-h', host.offsetHeight + 'px');
  setH();
  if (window.ResizeObserver) new ResizeObserver(setH).observe(host);
  window.addEventListener('resize', setH);

  /* ── Desktop side panel ─────────────────────────────────────────────── */
  const mq = window.matchMedia('(min-width: 1200px)');
  const applyWide = () => document.body.classList.toggle('wide', mq.matches);
  document.addEventListener('DOMContentLoaded', applyWide);
  if (document.body) applyWide();
  const onChange = () => {
    applyWide();
    // inline detail rows (narrow) and the panel (wide) are built differently,
    // so re-render once when crossing the breakpoint
    if (typeof lastRenderArgs !== 'undefined' && lastRenderArgs && typeof render === 'function') render(...lastRenderArgs);
    else window.syncSidePanel();
  };
  mq.addEventListener ? mq.addEventListener('change', onChange) : mq.addListener(onChange);

  window.syncSidePanel = function () {
    const panel = document.getElementById('side-panel');
    if (!panel) return;
    const row = document.querySelector('#tbody tr.team-row.expanded');
    if (!row) {
      panel.innerHTML = '<div class="sp-empty">Select a team to see their squad.</div>';
      return;
    }
    const det   = row.nextElementSibling;
    const squad = det && det.classList.contains('detail-row') ? det.querySelector('.squad-section') : null;
    const name = row.querySelector('.team-name');
    const rm = row.querySelector('.rk-main'), ro = row.querySelector('.rk-ov > span:first-child');
    const rank = rm ? rm.textContent : (row.querySelector('td.pos')?.firstChild?.textContent || '').trim();
    const rankHtml = rank ? `<span class="sp-rank">${rank}.</span>${ro ? ` <span class="sp-rank-ov">${ro.textContent}</span>` : ''} ` : '';
    panel.innerHTML =
      `<div class="sp-head"><div class="sp-name">${rankHtml}${name ? name.innerHTML : ''}</div></div>` +
      (squad ? squad.outerHTML : '<div class="sp-empty">No squad data for this gameweek.</div>');
  };

  // Expand/collapse without a network refetch on wide screens (the panel is
  // fed from the already-rendered rows). Returns true when it handled it.
  window.fastExpand = function (teamId) {
    if (!document.body.classList.contains('wide')) return false;
    document.querySelectorAll('#tbody tr.team-row').forEach(tr => {
      const on = teamId != null && String(tr.dataset.team) === String(teamId);
      tr.classList.toggle('expanded', on);
      const det = tr.nextElementSibling;
      if (det && det.classList.contains('detail-row')) det.style.display = on ? '' : 'none';
    });
    window.syncSidePanel();
    return true;
  };
})();
