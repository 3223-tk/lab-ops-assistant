<script setup>
import { ref, onMounted } from 'vue'
import { api } from '../api'

const orders = ref([])
const loading = ref(true)
const error = ref('')
const formError = ref('')
const filter = ref({ device_id: '', status: '', limit: 20 })
const form = ref({ device_id: '', title: '', fault_desc: '', priority: 2, reporter: '' })
const statusText = { open: '待处理', processing: '处理中', closed: '已关闭' }

async function load() {
  loading.value = true
  error.value = ''
  const params = { limit: filter.value.limit }
  if (filter.value.device_id) params.device_id = filter.value.device_id
  if (filter.value.status) params.status = filter.value.status
  try {
    orders.value = await api.orders(params)
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function create() {
  formError.value = ''
  if (!form.value.device_id || !form.value.title.trim()) {
    formError.value = '设备 ID 和标题必填'
    return
  }
  try {
    await api.createOrder({ ...form.value, device_id: Number(form.value.device_id) })
    form.value = { device_id: '', title: '', fault_desc: '', priority: 2, reporter: '' }
    await load()
  } catch (e) {
    formError.value = e.message
  }
}

async function closeOrder(id) {
  try {
    await api.updateStatus(id, 'closed')
    await load()
  } catch (e) {
    error.value = e.message
  }
}
onMounted(load)
</script>

<template>
  <section class="card">
    <div class="card-head"><h2>新建工单</h2></div>
    <div class="row">
      <div class="field"><label>设备 ID</label><input v-model="form.device_id" type="number" placeholder="1" /></div>
      <div class="field" style="flex:2"><label>标题</label><input v-model="form.title" placeholder="主轴异响" /></div>
      <div class="field"><label>优先级</label><input v-model.number="form.priority" type="number" min="1" max="5" /></div>
      <div class="field"><label>报修人</label><input v-model="form.reporter" placeholder="张三" /></div>
    </div>
    <div class="field" style="margin-top:12px"><label>异常描述</label><input v-model="form.fault_desc" placeholder="设备报警，待排查" /></div>
    <button class="primary" @click="create">提交</button>
    <p v-if="formError" class="error">{{ formError }}</p>
  </section>

  <section class="card">
    <div class="card-head"><h2>工单列表</h2><button @click="load">刷新</button></div>
    <div class="row" style="margin-bottom:14px">
      <div class="field"><label>设备 ID</label><input v-model="filter.device_id" type="number" placeholder="全部" /></div>
      <div class="field"><label>状态</label>
        <select v-model="filter.status">
          <option value="">全部</option><option value="open">待处理</option>
          <option value="processing">处理中</option><option value="closed">已关闭</option>
        </select>
      </div>
      <div class="field"><label>条数</label><input v-model.number="filter.limit" type="number" min="1" max="100" /></div>
      <button @click="load">筛选</button>
    </div>
    <p v-if="error" class="error">操作失败：{{ error }}</p>
    <p v-else-if="loading" class="muted">加载中…</p>
    <table v-else>
      <thead><tr><th>工单号</th><th>设备</th><th>标题</th><th>优先级</th><th>状态</th><th>创建时间</th><th></th></tr></thead>
      <tbody>
        <tr v-for="o in orders" :key="o.order_id">
          <td>#{{ o.order_id }}</td>
          <td>{{ o.device_id }}</td>
          <td>{{ o.title }}</td>
          <td>{{ o.priority }}</td>
          <td><span class="tag" :class="o.status">{{ statusText[o.status] || o.status }}</span></td>
          <td>{{ String(o.created_at).replace('T', ' ').slice(0, 16) }}</td>
          <td><button v-if="o.status !== 'closed'" @click="closeOrder(o.order_id)">关闭</button></td>
        </tr>
      </tbody>
    </table>
    <p v-if="!loading && !error && orders.length === 0" class="muted">没有符合条件的工单</p>
  </section>
</template>
