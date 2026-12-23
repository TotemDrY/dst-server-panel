<template>
  <div class="cycle-select" :class="{ disabled, legacy }">
    <button type="button" class="cycle-arrow prev" :disabled="disabled || options.length < 2"
            aria-label="上一个选项" @click="step(-1)">‹</button>
    <button type="button" class="cycle-value" :disabled="disabled" :title="selectedLabel"
            @click="step(1)"><span class="cycle-value-label">{{ selectedLabel }}</span></button>
    <button type="button" class="cycle-arrow next" :disabled="disabled || options.length < 2"
            aria-label="下一个选项" @click="step(1)">›</button>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  modelValue: { type: [String, Number, Boolean], default: '' },
  options: { type: Array, default: () => [] },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue', 'change'])

const normalized = computed(() => {
  const options = props.options.map(option =>
    typeof option === 'object' ? option : { label: String(option), value: option })
  if (!options.some(option => option.value === props.modelValue)) {
    options.unshift({ label: `旧值：${String(props.modelValue)}（当前版本不支持）`, value: props.modelValue })
  }
  return options
})
const legacy = computed(() => props.options.every(option =>
  (typeof option === 'object' ? option.value : option) !== props.modelValue))
const selectedIndex = computed(() => normalized.value.findIndex(option => option.value === props.modelValue))
const selectedLabel = computed(() => normalized.value[selectedIndex.value]?.label ?? '—')

function step(direction) {
  if (props.disabled || normalized.value.length < 2) return
  const base = selectedIndex.value < 0 ? (direction > 0 ? -1 : 0) : selectedIndex.value
  const index = (base + direction + normalized.value.length) % normalized.value.length
  const value = normalized.value[index].value
  emit('update:modelValue', value)
  emit('change', value)
}
</script>
