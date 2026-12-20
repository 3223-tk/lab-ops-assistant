<template>
  <div class="app">
    <header class="topbar">
      <div class="brand">实验室设备与工单系统</div>
      <nav>
        <RouterLink to="/devices">设备</RouterLink>
        <RouterLink to="/orders">工单</RouterLink>
        <RouterLink to="/ask">文档问答</RouterLink>
      </nav>
    </header>
    <main class="content">
      <RouterView />
    </main>
    <AssistantChat />
  </div>
</template>

<script setup>
import AssistantChat from './components/AssistantChat.vue'
</script>
