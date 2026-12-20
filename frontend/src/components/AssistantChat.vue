<script setup>
import { ref, nextTick } from 'vue'
import { api } from '../api'

const open = ref(false)
const question = ref('')
const busy = ref(false)
const messages = ref([])
const token = ref(localStorage.getItem('assistant_token') || '')
const roleLabel = ref(localStorage.getItem('assistant_role') || 'viewer')
const err = ref('')
const threadEl = ref(null)

const ACCOUNTS = [
  { u: 'admin', p: 'A@12345', r: 'admin' },
  { u: 'engineer', p: 'E@12345', r: 'engineer' },
  { u: 'viewer', p: 'V@12345', r: 'viewer' },
]

async function login(acc) {
  try {
    const r = await api.login(acc.u, acc.p)
    token.value = r.token
    roleLabel.value = r.role
    localStorage.setItem('assistant_token', r.token)
    localStorage.setItem('assistant_role', r.role)
    err.value = ''
  } catch (e) {
    err.value = e.message
  }
}

function scroll() {
  nextTick(() => { if (threadEl.value) threadEl.value.scrollTop = threadEl.value.scrollHeight })
}

async function send() {
  const q = question.value.trim()
  if (!q || busy.value) return
  question.value = ''
  busy.value = true
  err.value = ''
  const msg = { role: 'user', text: q, steps: [], answer: '', sources: [], streaming: true }
  messages.value.push(msg)
  scroll()
  try {
    await api.agentStream(q, null, (name, data) => {
      if (name === 'start') msg.sessionId = data.session_id
      else if (name === 'step') msg.steps.push(data)
      else if (name === 'token') msg.answer += data.text
      else if (name === 'done') { msg.sources = data.sources; msg.streaming = false; msg.degraded = data.degraded }
      scroll()
    }, token.value)
    msg.streaming = false
  } catch (e) {
    msg.streaming = false
    err.value = e.message
  } finally {
    busy.value = false
    scroll()
  }
}

function clear() {
  messages.value = []
  err.value = ''
}
</script>

<template>
  <div class="assistant">
    <button class="assistant-fab" :class="{ open }" @click="open = !open" :aria-label="open ? '关闭助手' : '打开助手'">
      <svg width="30" height="30" viewBox="0 0 40 40" aria-hidden="true">
        <rect x="6" y="7" width="28" height="26" rx="9" class="bot-face"/>
        <rect x="3" y="15" width="5" height="11" rx="2.5" class="bot-face"/>
        <rect x="32" y="15" width="5" height="11" rx="2.5" class="bot-face"/>
        <circle cx="15" cy="19" r="2.2" class="bot-eye"/>
        <circle cx="25" cy="19" r="2.2" class="bot-eye"/>
        <path d="M15 26 Q20 30 25 26" class="bot-mouth"/>
        <line x1="20" y1="7" x2="20" y2="3" class="bot-face" stroke-width="2"/>
        <circle cx="20" cy="3" r="2" class="bot-face"/>
      </svg>
      <span v-if="!open" class="assistant-dot"></span>
    </button>

    <div v-if="open" class="assistant-panel">
      <div class="assistant-head">
        <svg width="34" height="34" viewBox="0 0 40 40" aria-hidden="true">
          <rect x="6" y="7" width="28" height="26" rx="9" class="bot-face"/>
          <circle cx="15" cy="19" r="2.2" class="bot-eye"/>
          <circle cx="25" cy="19" r="2.2" class="bot-eye"/>
          <path d="M15 26 Q20 30 25 26" class="bot-mouth"/>
        </svg>
        <div class="assistant-title">
          <strong>车间助手 · 小维</strong>
          <span>在线 · 能查工单和文档</span>
        </div>
        <button class="assistant-clear" @click="clear">清空</button>
      </div>

      <div class="assistant-role">
        <span>身份</span>
        <button v-for="a in ACCOUNTS" :key="a.u" :class="{ active: roleLabel === a.r }" @click="login(a)">{{ a.r }}</button>
      </div>

      <div ref="threadEl" class="assistant-thread">
        <p v-if="messages.length === 0" class="assistant-hint">问点什么，比如「EQ-001 维修中的工单有哪些？」</p>
        <div v-for="(m, i) in messages" :key="i" class="assistant-msg" :class="m.role">
          <template v-if="m.role === 'user'">
            <div class="bubble user">{{ m.text }}</div>
          </template>
          <template v-else>
            <div v-for="(s, si) in m.steps" :key="si" class="step-line">
              调用了 {{ s.tool }} <span :class="s.ok ? 'ok' : 'bad'">{{ s.ok ? '✓ 成功' : '✕ ' + (s.message || '失败') }}</span>
            </div>
            <div class="bubble bot">
              {{ m.answer }}<span v-if="m.streaming" class="caret"></span>
            </div>
            <div v-for="(s, si) in m.sources" :key="'s' + si" class="src-line">
              [{{ si + 1 }}] {{ s.title }} · 第 {{ s.chunk + 1 }} 段
            </div>
          </template>
        </div>
      </div>

      <p v-if="err" class="assistant-err">请求失败：{{ err }}</p>
      <div class="assistant-input">
        <input v-model="question" placeholder="问点什么…" :disabled="busy" @keyup.enter="send" />
        <button class="primary" :disabled="busy || !question.trim()" @click="send">{{ busy ? '…' : '发送' }}</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.assistant { position: fixed; right: 22px; bottom: 22px; z-index: 50; }
.assistant-fab {
  width: 52px; height: 52px; border-radius: 50%; border: none; padding: 0;
  display: flex; align-items: center; justify-content: center; cursor: pointer;
  background: #2563eb; box-shadow: 0 4px 14px rgba(37,99,235,.35);
  margin-left: auto;
}
.assistant-fab:hover { background: #1d4ed8; }
.bot-face { fill: #fff; }
.bot-eye { fill: #2563eb; }
.bot-mouth { fill: none; stroke: #2563eb; stroke-width: 1.8; stroke-linecap: round; }
.assistant-dot {
  position: absolute; top: 2px; right: 2px; width: 10px; height: 10px;
  border-radius: 50%; background: #22c55e; border: 2px solid #fff;
}
.assistant-panel {
  position: absolute; right: 0; bottom: 64px; width: 380px; height: 520px;
  background: #fff; border: 1px solid #e3e6ea; border-radius: 14px;
  box-shadow: 0 8px 30px rgba(0,0,0,.14); display: flex; flex-direction: column; overflow: hidden;
}
.assistant-head {
  display: flex; align-items: center; gap: 10px; padding: 12px 14px; border-bottom: 1px solid #eef0f2;
}
.assistant-head .bot-face { fill: #2563eb; }
.assistant-head .bot-eye { fill: #fff; }
.assistant-head .bot-mouth { stroke: #fff; }
.assistant-title { display: flex; flex-direction: column; }
.assistant-title strong { font-size: 14px; }
.assistant-title span { font-size: 12px; color: #57606a; }
.assistant-clear { margin-left: auto; padding: 4px 10px; font-size: 12px; }
.assistant-role { display: flex; align-items: center; gap: 6px; padding: 8px 14px; border-bottom: 1px solid #eef0f2; }
.assistant-role span { font-size: 12px; color: #57606a; margin-right: 2px; }
.assistant-role button { padding: 3px 9px; font-size: 12px; border-radius: 12px; }
.assistant-role button.active { background: #2563eb; border-color: #2563eb; color: #fff; }
.assistant-thread { flex: 1; overflow-y: auto; padding: 14px; display: flex; flex-direction: column; gap: 12px; }
.assistant-hint { color: #8b949e; font-size: 13px; text-align: center; margin-top: 30px; }
.assistant-msg { display: flex; flex-direction: column; gap: 6px; }
.assistant-msg.user { align-items: flex-end; }
.bubble { padding: 9px 13px; border-radius: 12px; font-size: 13px; line-height: 1.6; max-width: 92%; white-space: pre-wrap; }
.bubble.user { background: #eef4ff; color: #1d4ed8; }
.bubble.bot { background: #f6f8fa; border: 1px solid #eef0f2; }
.step-line { font-size: 12px; color: #57606a; background: #fafbfc; border-radius: 10px; padding: 3px 9px; align-self: flex-start; }
.step-line .ok { color: #1a7f37; }
.step-line .bad { color: #c62828; }
.src-line { font-size: 11px; color: #8b949e; }
.caret { display: inline-block; width: 7px; height: 13px; background: #2563eb; vertical-align: -2px; margin-left: 2px; animation: blink 1s steps(2) infinite; }
@keyframes blink { 50% { opacity: 0; } }
.assistant-err { color: #c62828; font-size: 12px; margin: 0 14px 6px; }
.assistant-input { display: flex; gap: 8px; padding: 10px 14px; border-top: 1px solid #eef0f2; }
.assistant-input input { flex: 1; min-width: 0; }
</style>
