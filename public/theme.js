// Apply the preference before styles load; storage can be disabled in private browsers.
(() => {
  let saved;
  try { saved = localStorage.getItem('grid-ohio-theme'); } catch {}
  const systemDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  document.documentElement.dataset.theme = ['light','dark'].includes(saved) ? saved : systemDark ? 'dark' : 'light';
})();
