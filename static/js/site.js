(() => {
  document.querySelectorAll('[data-toggle-target]').forEach(button => button.addEventListener('click', () => {
    const target = document.getElementById(button.dataset.toggleTarget);
    if (!target) return;
    const isOpen = target.hidden;
    target.hidden = !isOpen;
    button.setAttribute('aria-expanded', String(isOpen));
  }));
})();
