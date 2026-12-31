'use strict';

const installButton = document.getElementById('install-staff');
let installPrompt;

window.addEventListener('beforeinstallprompt', event => {
  event.preventDefault();
  installPrompt = event;
  installButton.hidden = false;
});

installButton.addEventListener('click', async () => {
  const prompt = installPrompt;
  if (!prompt) return;
  installPrompt = null;
  installButton.hidden = true;
  try {
    await prompt.prompt();
  } catch {
    // The browser's own install menu remains available.
  }
});

window.addEventListener('appinstalled', () => {
  installPrompt = null;
  installButton.hidden = true;
});

if (window.isSecureContext && 'serviceWorker' in navigator) {
  navigator.serviceWorker.register('/staff-sw.js').catch(() => {
    // A worker registration failure must not block staff sign-in.
  });
}
