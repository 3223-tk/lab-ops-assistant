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
  login: (username, password) => request('/login', {
    method: 'POST', body: JSON.stringify({ username, password }),
  }),
  agent: (question, sessionId) => request('/agent', {
    method: 'POST', body: JSON.stringify({ question, session_id: sessionId }),
  }),
  // SSE 流式：onEvent(name, data) 逐条回调，返回 Promise 在流结束后 resolve
  agentStream: async (question, sessionId, onEvent, token) => {
    const headers = { 'Content-Type': 'application/json' }
    if (token) headers['Authorization'] = 'Bearer ' + token
    const res = await fetch('/api/agent/stream', {
      method: 'POST', headers,
      body: JSON.stringify({ question, session_id: sessionId }),
    })
    if (!res.ok) {
      const body = await res.json().catch(() => ({}))
      throw new Error(body.detail || `HTTP ${res.status}`)
    }
    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buf = ''
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buf += decoder.decode(value, { stream: true })
      let sep
      while ((sep = buf.indexOf('\n\n')) !== -1) {
        const frame = buf.slice(0, sep)
        buf = buf.slice(sep + 2)
        let name = 'message', data = ''
        for (const line of frame.split('\n')) {
          if (line.startsWith('event:')) name = line.slice(6).trim()
          else if (line.startsWith('data:')) data += line.slice(5).trim()
        }
        if (data) {
          try { onEvent(name, JSON.parse(data)) } catch (e) { /* ignore bad frame */ }
        }
      }
    }
  },
}
