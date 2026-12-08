const API_BASE = '/api/v1';

export function getToken() {
  return localStorage.getItem('mf_auth_token');
}

export function setToken(token) {
  if (token) {
    localStorage.setItem('mf_auth_token', token);
  } else {
    localStorage.removeItem('mf_auth_token');
  }
}

async function request(path, options = {}) {
  const token = getToken();
  const headers = { ...(options.headers || {}) };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  if (!(options.body instanceof FormData) && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (res.status === 204) {
    return null;
  }

  const contentType = res.headers.get('content-type') || '';
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    if (contentType.includes('application/json')) {
      const errData = await res.json();
      if (typeof errData.detail === 'string') {
        msg = errData.detail;
      } else if (Array.isArray(errData.detail)) {
        msg = errData.detail.map((e) => e.msg || JSON.stringify(e)).join('; ');
      }
    }
    const err = new Error(msg);
    err.status = res.status;
    throw err;
  }

  if (contentType.includes('application/json')) {
    return res.json();
  }
  return res;
}

export async function downloadBlob(path, defaultFilename) {
  const token = getToken();
  const res = await fetch(`${API_BASE}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) {
    let msg = `Download failed (${res.status})`;
    try {
      const data = await res.json();
      msg = data.detail || msg;
    } catch {
      // ignore non-json
    }
    throw new Error(msg);
  }
  const blob = await res.blob();
  const cd = res.headers.get('content-disposition') || '';
  const match = cd.match(/filename=([^;]+)/i);
  const filename = match ? match[1].replace(/"/g, '').trim() : defaultFilename;

  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const api = {
  getGoogleConfig: () => request('/auth/google/config'),
  loginWithGoogleCredential: (credential) =>
    request('/auth/google', { method: 'POST', body: JSON.stringify({ credential }) }),
  register: (payload) => request('/auth/register', { method: 'POST', body: JSON.stringify(payload) }),
  login: (payload) => request('/auth/login', { method: 'POST', body: JSON.stringify(payload) }),
  getMe: () => request('/auth/me'),
  updateMe: (payload) => request('/auth/me', { method: 'PUT', body: JSON.stringify(payload) }),

  searchSchemes: (params) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '')
    ).toString();
    return request(`/schemes/search?${qs}`);
  },
  getNavOnDate: (schemeCode, targetDate) =>
    request(`/schemes/${schemeCode}/nav-on-date?target_date=${encodeURIComponent(targetDate)}`),

  getOverview: () => request('/portfolios/overview'),
  listPortfolios: () => request('/portfolios'),
  createPortfolio: (payload) => request('/portfolios', { method: 'POST', body: JSON.stringify(payload) }),
  updatePortfolio: (id, payload) =>
    request(`/portfolios/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  deletePortfolio: (id) => request(`/portfolios/${id}`, { method: 'DELETE' }),

  getPortfolioSummary: (id) => request(`/portfolios/${id}/summary`),
  getPortfolioHistory: (id) => request(`/portfolios/${id}/valuation-history`),
  listTransactions: (id) => request(`/portfolios/${id}/transactions`),
  addTransaction: (id, payload) =>
    request(`/portfolios/${id}/transactions`, { method: 'POST', body: JSON.stringify(payload) }),
  deleteTransaction: (id, txId) =>
    request(`/portfolios/${id}/transactions/${txId}`, { method: 'DELETE' }),
  importTransactionsCsv: (id, file) => {
    const fd = new FormData();
    fd.append('file', file);
    return request(`/portfolios/${id}/transactions/import-csv`, { method: 'POST', body: fd });
  },

  getRiskAnalytics: (id) => request(`/portfolios/${id}/analytics/risk`),
  getHealthScore: (id) => request(`/portfolios/${id}/analytics/health`),

  getAdvisorStatus: () => request('/advisor/status'),
  getAdvisorInsights: (id) => request(`/portfolios/${id}/advisor/insights`),
  askAdvisor: (id, payload) =>
    request(`/portfolios/${id}/advisor/ask`, { method: 'POST', body: JSON.stringify(payload) }),

  getEtlStatus: () => request('/etl/status'),
  runEtl: (force = false) => request(`/etl/run?force=${force}`, { method: 'POST' }),
};
