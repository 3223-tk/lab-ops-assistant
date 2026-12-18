async function request(path, options = {}) {
  const res = await fetch('/api' + path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export const api = {
  devices: () => request('/devices'),
  orders: (params = {}) => {
    const q = new URLSearchParams(params).toString()
    return request('/orders' + (q ? '?' + q : ''))
  },
  createOrder: (data) => request('/orders', {
    method: 'POST', body: JSON.stringify(data),
  }),
  updateStatus: (id, status) => request(`/orders/${id}/status`, {
    method: 'PATCH', body: JSON.stringify({ status }),
  }),
  ask: (question, version = 'v2') => request(`/ask?version=${version}`, {
    method: 'POST', body: JSON.stringify({ question }),
  }),
}
