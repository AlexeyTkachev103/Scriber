// Browser requests and server capabilities.

export let options;

export async function loadOptions() {
  options = await json('/api/options');
  return options;
}

export async function request(url, method = 'GET', body, signal) {
  const headers = {'X-Scriber': '1'};
  if (body && !(body instanceof FormData)) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(body); }
  const response = await fetch(url, {method, headers, body, signal});
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error || `Request failed (${response.status}).`);
  }
  return response;
}

export const json = async (path, method, body, signal) => (await request(path, method, body, signal)).json();
