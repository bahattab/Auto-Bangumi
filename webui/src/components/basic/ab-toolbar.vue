<script lang="ts" setup>
// Action row above a list: search / filters / actions slots, with responsive wrapping
// defined in one place.
const { sticky = false } = defineProps<{
  /** Sticky at the top (long list pages) */
  sticky?: boolean;
}>();
</script>

<template>
  <div class="ab-toolbar" :class="{ 'ab-toolbar--sticky': sticky }">
    <div v-if="$slots.search" class="ab-toolbar-search">
      <slot name="search" />
    </div>
    <div v-if="$slots.filters" class="ab-toolbar-filters">
      <slot name="filters" />
    </div>
    <div v-if="$slots.actions" class="ab-toolbar-actions">
      <slot name="actions" />
    </div>
  </div>
</template>

<style lang="scss" scoped>
.ab-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  width: 100%;

  &--sticky {
    position: sticky;
    top: 0;
    z-index: var(--z-sticky);
    background: color-mix(in srgb, var(--color-bg) 92%, transparent);
    backdrop-filter: blur(6px);
    padding: 8px 0;
  }
}

.ab-toolbar-search {
  flex: 1;
  min-width: 180px;
}

.ab-toolbar-filters {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.ab-toolbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-inline-start: auto;
}
</style>
