const form = document.querySelector('#login-form');
const button = form.querySelector('button');
const error = document.querySelector('#login-error');

form.addEventListener('submit', async event => {
  event.preventDefault();
  button.disabled = true;
  error.textContent = '';
  try {
    const response = await fetch('/api/session', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    });
    if (!response.ok) {
      const result = await response.json();
      throw new Error(result.message);
    }
    location.replace('/wall');
  } catch (failure) {
    error.textContent = failure.message || '登录失败，请重试。';
  } finally {
    button.disabled = false;
  }
});
