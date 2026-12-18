<template>
  <div class="cycle-select" :class="{ disabled }">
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

const normalized = computed(() => props.options.map(option =>
  typeof option === 'object' ? option : { label: String(option), value: option }))
const selectedIndex = computed(() => {
  const index = normalized.value.findIndex(option => option.value === props.modelValue)
  return index < 0 ? 0 : index
})
const selectedLabel = computed(() => normalized.value[selectedIndex.value]?.label ?? '—')

function step(direction) {
  if (props.disabled || normalized.value.length < 2) return
  const index = (selectedIndex.value + direction + normalized.value.length) % normalized.value.length
  const value = normalized.value[index].value
  emit('update:modelValue', value)
  emit('change', value)
}
</script>
