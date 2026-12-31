// Apply dark mode before rendering to avoid a flash. CSP is script-src 'self', so this cannot be an inline script.
(function () {
  const saved = localStorage.getItem('theme');
  const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  if (saved === 'dark' || (!saved && prefersDark))
    document.documentElement.classList.add('dark');
})();
