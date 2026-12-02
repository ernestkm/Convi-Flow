// Developed By Ernest Manamela
// Apply saved theme before first paint to prevent a flash of the wrong theme.
// Kept as an external file so the served Content-Security-Policy can be
// `script-src 'self'` with no inline-script exceptions.
(function () {
  var t = localStorage.getItem('convi-flow-theme') || 'system';
  var dark = t === 'dark' || (t === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
  if (dark) document.documentElement.classList.add('dark');
})();
