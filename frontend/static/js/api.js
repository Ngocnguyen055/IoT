export class LoginRequiredError extends Error {
  constructor() {
    super('Cần đăng nhập');
    this.name = 'LoginRequiredError';
  }
}

function historyQuery(parameters) {
  const query = new URLSearchParams();
  for (const name of ['snapshot', 'before', 'after', 'q', 'since', 'until']) {
    if (parameters[name] != null) query.set(name, parameters[name]);
  }
  const suffix = query.toString();
  return suffix ? `?${suffix}` : '';
}

export function createApi({fetchImpl = globalThis.fetch.bind(globalThis), onUnauthorized = () => globalThis.location.assign('/login')} = {}) {
  let redirected = false;

  async function request(url, message, options = {}) {
    const response = await fetchImpl(url, {cache: 'no-store', credentials: 'same-origin', ...options});
    if (response.status === 401) {
      if (!redirected) {
        redirected = true;
        onUnauthorized();
      }
      throw new LoginRequiredError();
    }
    if (!response.ok) {
      const data = await response.json().catch(() => null);
      throw new Error(data?.error || message);
    }
    return response.json();
  }

  return {
    status: () => request('/api/dashboard', 'Không thể đọc API'),
    alert: identifier => request(`/api/alerts/${encodeURIComponent(identifier)}`, 'Không thể đọc sự kiện'),
    resolveAlert: (identifier, snapshot, filters) => request(`/api/alerts/${encodeURIComponent(identifier)}/resolve`
      + historyQuery({...filters, snapshot}), 'Không thể lưu trạng thái sự kiện', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: '{}',
    }),
    resolveAllAlerts: (snapshot, filters) => request('/api/alerts/resolve-all', 'Không thể xử lý tất cả sự kiện', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({...filters, snapshot: String(snapshot)}),
    }),
    eventTrack: identifier => request(`/api/alerts/${encodeURIComponent(identifier)}/track`, 'Không thể đọc hành trình sự kiện'),
    sosWaveform: identifier => request(`/api/alerts/${encodeURIComponent(identifier)}/waveform`, 'Không thể đọc dạng sóng SOS'),
    alerts: (parameters = {}) => request('/api/alerts' + historyQuery(parameters), 'Không thể đọc lịch sử cảnh báo'),
    track: (device, hours, scope) => request(`/api/track?device_id=${encodeURIComponent(device)}&hours=${hours}`
      + (scope === 'sos' ? '&scope=sos' : ''), 'Không thể đọc hành trình'),
    locate: device => request('/api/command', 'Không thể gửi lệnh định vị', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({device_id: device, command: 'LOCATE'}),
    }),
  };
}
