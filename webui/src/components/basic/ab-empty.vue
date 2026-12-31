<script lang="ts" setup>
// Soft Ink empty state: left-aligned explanatory text + one next action —
// teach the user how to use the UI, rather than a centered icon block + “No data”.
const { description = '' } = defineProps<{
  title: string;
  description?: string;
}>();
</script>

<template>
  <div class="ab-empty">
    <p class="ab-empty-title">
      {{ title }}
    </p>
    <p v-if="description" class="ab-empty-description">
      {{ description }}
    </p>
    <div v-if="$slots.action" class="ab-empty-action">
      <slot name="action" />
    </div>
  </div>
</template>

<style lang="scss" scoped>
.ab-empty {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  padding: 18px;
  border: 1px dashed var(--color-border-hover);
  border-radius: var(--radius-md);
}

.ab-empty-title {
  margin: 0;
  font-size: 14.5px;
  font-weight: 600;
  color: var(--color-text);
}

.ab-empty-description {
  margin: 0;
  font-size: 13px;
  color: var(--color-text-secondary);
  max-width: 52ch;
}

.ab-empty-action {
  margin-top: 6px;
}
</style>
