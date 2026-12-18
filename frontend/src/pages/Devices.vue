<script setup>
import { ref, onMounted } from 'vue'
import { api } from '../api'

const devices = ref([])
const loading = ref(true)
const error = ref('')
const statusText = { in_use: '在用', idle: '闲置', maintenance: '维修中', scrapped: '报废' }

async function load() {
  loading.value = true
  error.value = ''
  try {
    devices.value = await api.devices()
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
onMounted(load)
</script>

<template>
  <section class="card">
    <div class="card-head">
      <h2>设备列表</h2>
      <button @click="load">刷新</button>
    </div>
    <p v-if="error" class="error">加载失败：{{ error }}</p>
    <p v-else-if="loading" class="muted">加载中…</p>
    <table v-else>
      <thead>
        <tr><th>编号</th><th>名称</th><th>型号</th><th>位置</th><th>状态</th><th>安装日期</th></tr>
      </thead>
      <tbody>
        <tr v-for="d in devices" :key="d.device_id">
          <td>{{ d.device_code }}</td>
          <td>{{ d.name }}</td>
          <td>{{ d.model || '—' }}</td>
          <td>{{ d.location || '—' }}</td>
          <td><span class="tag" :class="d.status">{{ statusText[d.status] || d.status }}</span></td>
          <td>{{ d.installed_at || '—' }}</td>
        </tr>
      </tbody>
    </table>
    <p v-if="!loading && !error && devices.length === 0" class="muted">暂无设备</p>
  </section>
</template>
