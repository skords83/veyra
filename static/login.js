const form = document.querySelector('#login-form');
form.addEventListener('submit', async event => {
  event.preventDefault();
  const button = form.querySelector('button');
  const status = form.querySelector('.status');
  button.disabled = true;
  status.textContent = 'Anmeldung wird geprüft …';
  try {
    const response = await fetch('/auth/login', {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-Veyra-Login': '1' },
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    });
    const data = await response.json();
    if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : 'Bitte Eingaben prüfen.');
    location.replace('/' + location.hash);
  } catch (error) {
    status.textContent = error.message || 'Anmeldung derzeit nicht möglich.';
    form.elements.password.value = '';
    form.elements.password.focus();
  } finally {
    button.disabled = false;
  }
});
