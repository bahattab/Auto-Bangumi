<script lang="ts" setup>
// Count/dot badge (notification center etc.): shows max+ on overflow, hidden when count
// is 0.
const {
  count = 0,
  dot = false,
  max = 99,
} = defineProps<{
  count?: number;
  /** Show only a small dot (no number) */
  dot?: boolean;
  max?: number;
}>();

const visible = computed(() => dot || count > 0);
const text = computed(() => (count > max ? `${max}+` : String(count)));
</script>

<template>
  <span
    v-if="visible"
    class="ab-badge"
    :class="{ 'ab-badge--dot': dot }"
    aria-hidden="true"
  >
    <template v-if="!dot">{{ text }}</template>
  </span>
</template>

<style lang="scss" scoped>
.ab-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 17px;
  height: 17px;
  padding: 0 5px;
  border-radius: var(--radius-full);
  background: var(--color-danger);
  color: var(--color-white);
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
  font-variant-numeric: tabular-nums;

  &--dot {
    min-width: 8px;
    width: 8px;
    height: 8px;
    padding: 0;
  }
}
</style>
