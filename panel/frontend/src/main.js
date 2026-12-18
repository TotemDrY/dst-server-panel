import { createApp } from 'vue'
import { createPinia } from 'pinia'
import {
  ElAlert, ElButton, ElCard, ElCheckbox, ElCheckboxGroup, ElDialog, ElDrawer, ElDropdown,
  ElDropdownItem, ElDropdownMenu, ElEmpty, ElForm, ElFormItem, ElIcon,
  ElInput, ElInputNumber, ElLink, ElLoading, ElOption, ElProgress,
  ElRadioButton, ElRadioGroup, ElResult, ElSelect, ElSkeleton, ElSwitch,
  ElTabPane, ElTable, ElTableColumn, ElTabs, ElTag, ElTooltip, ElUpload,
} from 'element-plus'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import '@free-fonts/lxgw-wenkai/lxgw-wenkai.css'
import App from './App.vue'
import router from './router'
import './styles.css'

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.use(ElLoading)
for (const component of [
  ElAlert, ElButton, ElCard, ElCheckbox, ElCheckboxGroup, ElDialog, ElDrawer, ElDropdown,
  ElDropdownItem, ElDropdownMenu, ElEmpty, ElForm, ElFormItem, ElIcon,
  ElInput, ElInputNumber, ElLink, ElOption, ElProgress, ElRadioButton,
  ElRadioGroup, ElResult, ElSelect, ElSkeleton, ElSwitch, ElTabPane,
  ElTable, ElTableColumn, ElTabs, ElTag, ElTooltip, ElUpload,
]) {
  app.component(component.name, component)
}
document.documentElement.classList.add('dark')
app.mount('#app')
