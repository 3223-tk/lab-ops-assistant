import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'
import Devices from './pages/Devices.vue'
import Orders from './pages/Orders.vue'
import Ask from './pages/Ask.vue'
import './style.css'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/devices' },
    { path: '/devices', name: 'devices', component: Devices },
    { path: '/orders', name: 'orders', component: Orders },
    { path: '/ask', name: 'ask', component: Ask },
  ],
})

createApp(App).use(router).mount('#app')
