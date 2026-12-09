<script setup lang="ts">
defineProps<{
  label: string
  value: string | number
  unit?: string
  note?: string
  tone?: 'light' | 'dark' | 'red'
}>()
</script>

<template>
  <div class="card stat" :class="tone">
    <div>
      <div class="stat-label">{{ label }}</div>
      <div class="stat-value">
        {{ value }}<span v-if="unit" class="stat-unit">{{ unit }}</span>
      </div>
    </div>
    <div v-if="note" class="stat-note">{{ note }}</div>
  </div>
</template>
