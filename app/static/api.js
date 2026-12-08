export class RequestError extends Error {
  constructor(status, result) {
    super(result.message || '请求失败，请稍后重试。');
    this.status = status;
    this.code = result.code;
    this.details = result.details;
  }
}

export async function api(path, options = {}) {
  const {method = 'GET', data, csrf, key, signal} = options;
  const headers = {};
  if (data !== undefined) headers['Content-Type'] = 'application/json';
  if (csrf) headers['X-CSRF-Token'] = csrf;
  if (key) headers['Idempotency-Key'] = key;
  let response;
  try {
    response = await fetch(path, {
      method, headers, signal: signal ?? AbortSignal.timeout(8000),
      body: data === undefined ? undefined : JSON.stringify(data),
    });
  } catch {
    throw new RequestError(0, {message: '连接中断，请同步后重试。'});
  }
  if (response.status === 204) return null;
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new RequestError(response.status, result);
  return result;
}

export function requestKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return [...bytes].map(byte => byte.toString(16).padStart(2, '0')).join('');
}
