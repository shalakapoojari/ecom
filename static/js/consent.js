(() => {
  const banner = document.getElementById('cookie-consent');
  if (!banner) return;
  const key = 'shivani-cookie-consent';
  if (!localStorage.getItem(key)) banner.hidden = false;
  document.getElementById('cookie-accept')?.addEventListener('click', () => { localStorage.setItem(key, 'analytics'); banner.remove(); });
  document.getElementById('cookie-reject')?.addEventListener('click', () => { localStorage.setItem(key, 'essential'); banner.remove(); });
})();
