import { onBeforeUnmount, provide } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import { useAuthStore } from './store'

export const beforeScopeChange = Symbol('beforeScopeChange')

export function useDraftGuard(dirty, busy = () => false) {
  const auth = useAuthStore()
  async function allow() {
    if (!auth.user) return true
    if (busy()) return false
    if (!dirty()) return true
    try {
      await ElMessageBox.confirm('仍有未保存的修改。离开后这些修改将丢失。', '放弃修改？', {
        type: 'warning', confirmButtonText: '放弃修改', cancelButtonText: '继续编辑',
      })
      return true
    } catch {
      return false
    }
  }
  function beforeUnload(event) {
    if (dirty() || busy()) {
      event.preventDefault()
      event.returnValue = ''
    }
  }
  window.addEventListener('beforeunload', beforeUnload)
  onBeforeUnmount(() => window.removeEventListener('beforeunload', beforeUnload))
  onBeforeRouteLeave(allow)
  provide(beforeScopeChange, allow)
  return allow
}
