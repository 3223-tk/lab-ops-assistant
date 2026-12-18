<script setup>
import { ref } from 'vue'
import { api } from '../api'

const question = ref('')
const answer = ref('')
const sources = ref([])
const rewritten = ref('')
const version = ref('v2')
const loading = ref(false)
const error = ref('')
const samples = [
  'A-102 主轴异响是谁处理的？',
  'B-207 温控异常的报警代码是什么？',
  'EQ-001 的采购价格是多少？',
  '那个主轴老响的机器是谁修的？',
  '温度控制柜报警代码是哪个？',
]

async function ask(q) {
  if (q) question.value = q
  if (!question.value.trim()) return
  loading.value = true
  error.value = ''
  answer.value = ''
  sources.value = []
  rewritten.value = ''
  try {
    const r = await api.ask(question.value, version.value)
    answer.value = r.answer
    sources.value = r.sources
    rewritten.value = r.rewritten_query && r.rewritten_query !== question.value
      ? r.rewritten_query : ''
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="card">
    <div class="card-head"><h2>文档问答</h2></div>
    <p class="muted" style="margin-top:0">基于设备台账、维修记录与点检规范回答，答案会标注依据的片段。</p>
    <div class="row">
      <div class="field" style="flex:4"><input v-model="question" placeholder="问点什么…" @keyup.enter="ask()" /></div>
      <div class="field" style="flex:1">
        <select v-model="version" style="width:100%">
          <option value="v2">v2 重排+术语映射</option>
          <option value="v1">v1 字面检索</option>
        </select>
      </div>
      <button class="primary" :disabled="loading" @click="ask()">{{ loading ? '查询中…' : '提问' }}</button>
    </div>
    <div style="margin-top:12px; display:flex; gap:8px; flex-wrap:wrap">
      <button v-for="s in samples" :key="s" @click="ask(s)">{{ s }}</button>
    </div>
    <p v-if="error" class="error">请求失败：{{ error }}</p>
    <div v-if="answer" style="margin-top:16px">
      <div class="answer">{{ answer }}</div>
      <p v-if="rewritten" class="muted" style="margin:10px 0 0">查询扩展：{{ rewritten }}</p>
      <h3 style="margin-top:16px">引用片段</h3>
      <div v-for="(s, i) in sources" :key="i" class="source">
        [{{ i + 1 }}] {{ s.title }} · 第 {{ s.chunk + 1 }} 段 · 相关度 {{ s.score }}
      </div>
      <p v-if="sources.length === 0" class="muted">没有检索到相关片段</p>
    </div>
  </section>
</template>
