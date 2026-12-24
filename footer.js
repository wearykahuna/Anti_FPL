/* footer.js — the legal footer shared by every page.
   Add this line just before </body> on each page:
       <script src="footer.js"></script>
   It replaces any <footer> the page already has. */
(function () {
  // Fill these in once the company is registered, e.g.
  // 'Example Ltd. Registered in Ireland, company number 000000. Registered office: ...'
  const COMPANY = '';
  // Stays false until every yellow blank in about, privacy and terms is filled in.
  // While false, the footer shows the disclaimer and a contact email only.
  const LEGAL_READY = false;

  const old = document.querySelector('footer');
  if (old) old.remove();

  const f = document.createElement('footer');
  f.style.cssText = 'display:block;max-width:900px;margin:48px auto 0;padding-top:16px;' +
    'border-top:1px solid #e0e0e0;font-size:0.8rem;line-height:1.6;color:#666';
  const link = (href, text) => `<a href="${href}" style="color:#111;margin-right:18px;display:inline-block;padding:4px 0">${text}</a>`;
  const brand = '<span style="font-weight:800"><span style="color:#000">anti</span><span style="color:#d62828">fpl</span></span>';
  const fb = '<a href="mailto:feedback@antifpl.com" style="color:#d62828">feedback@antifpl.com</a>';
  const about =
    '<details id="about" style="max-width:720px;margin:0 0 14px;font-size:0.86rem;line-height:1.65;color:#444">' +
      `<summary style="cursor:pointer;font-size:0.92rem;font-weight:700;color:#111;padding:4px 0">About ${brand}</summary>` +
      '<div style="padding-top:6px">' +
      '<p style="margin:0 0 8px">Anti FPL is a fun alternative to FPL (Fantasy Premier League). A small community has been ' +
      'playing it in various guises over the years, growing out of places like Reddit and Discord, and many who have played ' +
      'for years have got the tactics down to an art form. It offers a different challenge to the main game, and its rules ' +
      'allow far more variety.</p>' +
      '<p style="margin:0 0 8px">This site grew out of a dashboard built for an Anti FPL mini league of a small group of mates. ' +
      'The feedback was positive, so this more public version has been created as a hobby and passion project, to see if ' +
      'others are interested.</p>' +
      `<p style="margin:0">Hope you enjoy it. Feedback is always welcome: ${fb}. Cheers, James</p>` +
    '</div></details>';
  f.innerHTML = about +
    '<nav aria-label="Site information" style="margin-bottom:8px">' +
      link('#about', 'About') + link('mailto:feedback@antifpl.com', 'Feedback') +
      (LEGAL_READY
        ? link('about.html#contact', 'Contact') + link('privacy.html', 'Privacy') + link('terms.html', 'Terms')
        : link('mailto:contact@antifpl.com', 'Contact')) +
    '</nav>' +
    '<p style="margin:0 0 6px">antifpl is an independent, unofficial fan site. It is not affiliated with, endorsed by or ' +
    'sponsored by the Premier League, Fantasy Premier League or any football club. Their names and trade marks ' +
    'belong to their respective owners.</p>' +
    `<p style="margin:0">&copy; ${new Date().getFullYear()} antifpl. Original site content only.</p>`;
  if (COMPANY) {
    const p = document.createElement('p');
    p.style.margin = '6px 0 0';
    p.textContent = COMPANY;
    f.appendChild(p);
  }
  document.body.appendChild(f);
  // The footer's "About" link (and a #about address) opens the collapsed section.
  const det = f.querySelector('#about');
  f.querySelector('a[href="#about"]').addEventListener('click', () => { det.open = true; });
  if (location.hash === '#about') det.open = true;
})();
