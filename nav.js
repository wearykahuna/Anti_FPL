/* nav.js — renders the shared header + league pills, and drives the desktop
   side panel. Load it (synchronously) right after
       <div id="site-header"></div>
       <script>window.NAV = { page:'leagues', league:'overall', ticker:true };</script>
   page:   'leagues' | 'gwstats' | 'players' | 'rules'
   league: 'overall' | 'second' | 'mini'      (leagues pages only)
   ticker: render the live badge / updated time / GW picker slots
   The mini league is deliberately NOT in the main nav: it only appears once
   someone has opened its direct link (remembered for the browser session). */
/* Global "Top slice" logic (shared by every page's Top-N Avg GW Score card /
   column). Tiered by league size — one place to change it for all seasons:
     <= 30 teams  : Top 3
     31 - 300     : Top 10%   (floor, min 3)
     > 300        : Top 10 (fixed) + Top 10%
   topTiers(teamCount) -> [{ short, label, size(teams) }]. The tier SET is
   chosen from teamCount (the header/pill); size(teams) re-applies that tier's
   rule to any team count (e.g. a single GW's rows), clamped to the table. */
window.topTiers = function (teamCount) {
  const fixed = k => ({
    short: `Top ${k}`,
    size: t => Math.min(k, t),
    label: t => `Top ${Math.min(k, t)}`,
  });
  const pct = {
    short: 'Top 10%',
    size: t => Math.min(t, Math.max(3, Math.floor(t * 0.10))),
    label: t => `Top 10% (${Math.min(t, Math.max(3, Math.floor(t * 0.10)))})`,
  };
  return teamCount <= 30 ? [fixed(3)] : teamCount <= 300 ? [pct] : [fixed(10), pct];
};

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
    badges:  { overall: 'badges.html',       second: 'badges.html?league=second',       mini: 'badges.html?league=mini' },
    cups:    { overall: 'cups.html',         second: 'cups.html?league=second',         mini: 'cups.html?league=mini' },
  };
  const playersHref = 'players.html' + (league === 'mini' ? '?from=mini_league' : '');
  const inStats = cfg.page === 'gwstats' || cfg.page === 'players' || cfg.page === 'badges';
  const tabs = [
    { id: 'leagues', label: 'Leagues', href: LEAGUE_HREF.leagues[league], active: cfg.page === 'leagues' },
    { id: 'stats',   label: 'Stats',   href: LEAGUE_HREF.gwstats[league], active: inStats },
    { id: 'cups',    label: 'Cups',    href: 'cups.html',                  active: cfg.page === 'cups' },
    { id: 'rules',   label: 'Rules',   href: 'rules.html',                 active: cfg.page === 'rules' },
  ];

  const host = document.getElementById('site-header');
  if (!host) return;
  host.innerHTML =
    '<div class="hdr-inner">' +
      '<a class="hdr-logo" href="index.html" aria-label="antifpl"><img class="lg-lion" src="logo_lion.svg" alt=""><img class="lg-word" src="logo_wordmark.svg" alt="antifpl"></a>' +
      '<nav class="nav-tabs">' +
        tabs.map(t => `<a class="nav-tab${t.active ? ' active' : ''}" href="${t.href}">${t.label}</a>`).join('') +
      '</nav>' +
      (cfg.ticker === false ? '' :
        '<div class="hdr-meta"><div id="live-badge-wrap"></div><div id="last-updated"></div>' +
        (cfg.picker === false ? '' : '<div id="gw-picker" class="gw-picker"></div>') + '</div>') +
    '</div>';

  // League pills live INSIDE the sticky header so they stay put while scrolling.
  if (cfg.page === 'leagues' || cfg.page === 'cups' || inStats) {
    const bar = document.createElement('div');
    bar.className = 'league-bar';
    let html = '';
    // League choice first (Overall | 2nd Chance | mini), matching the league tables;
    // the Stats sub-choice (Gameweek | Player stats) sits underneath it.
    if (cfg.page === 'leagues' || cfg.page === 'gwstats' || cfg.page === 'badges' || cfg.page === 'cups') {
      const href = LEAGUE_HREF[cfg.page];
      const pills = [
        { id: 'overall', label: 'Overall' },
        { id: 'second',  label: '2nd Chance' },
      ];
      if (miniSeen || league === 'mini') pills.push({ id: 'mini', label: MINI_NAME });
      html += '<div class="league-pills">' +
        pills.map(p => `<a class="lg-pill${p.id === league ? ' active' : ''}" href="${href[p.id]}">${p.label}</a>`).join('') + '</div>';
    }
    if (inStats) {
      // Top-level choice inside Stats: Gameweek stats | Player stats
      html += '<div class="league-pills sec-pills">' +
        `<a class="lg-pill${cfg.page === 'gwstats' ? ' active' : ''}" href="${LEAGUE_HREF.gwstats[league]}">Gameweek stats</a>` +
        `<a class="lg-pill${cfg.page === 'players' ? ' active' : ''}" href="${playersHref}">Player stats</a>` +
        `<a class="lg-pill${cfg.page === 'badges' ? ' active' : ''}" href="${LEAGUE_HREF.badges[league]}">&#11088; &#9899;</a></div>`;
    }
    bar.innerHTML = html;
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

  // Loading placeholder: the antifpl wordmark instead of bare text
  document.addEventListener('DOMContentLoaded', () => {
    const el = document.getElementById('state-msg');
    if (el && /^\s*Loading/i.test(el.textContent)) {
      const txt = el.textContent.trim();
      el.innerHTML = '<div class="ld-mark"><span class="b-a">anti</span><span class="b-f">fpl</span></div>' +
                     `<div class="ld-text">${txt}</div>`;
    }
  });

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
