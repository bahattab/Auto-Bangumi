<script lang="ts" setup>
const { title = 'title', flush = false } = defineProps<{
  title: string;
  /** Removes body padding (when the content has its own layout, e.g. edge-to-edge
      lists/tables) */
  flush?: boolean;
}>();
</script>

<template>
  <div class="container-card">
    <div class="container-header">
      <div class="container-title">
        {{ title }}
      </div>
      <slot name="title-right" />
    </div>

    <div class="container-body" :class="{ 'container-body--flush': flush }">
      <slot />
    </div>

    <div v-if="$slots.footer" class="container-footer">
      <slot name="footer" />
    </div>
  </div>
</template>

<style lang="scss" scoped>
.container-card {
  border-radius: var(--radius-md);
  border: 1px solid var(--color-border);
  transition: border-color var(--transition-normal);

  // The square-cornered background of the body/footer would cover the rounded border:
  // the last block follows the card radius.
  // overflow: hidden is not used, otherwise focus rings and positioned elements at the
  // card edge would be clipped
  > :last-child {
    border-radius: 0 0 calc(var(--radius-md) - 1px) calc(var(--radius-md) - 1px);
  }
}

.container-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 14px;
  min-height: 34px;
  background: transparent;
  color: var(--color-text-secondary);
  border-bottom: 1px solid var(--color-border);
  user-select: none;
  transition:
    color var(--transition-normal),
    border-color var(--transition-normal);

  // Touch buttons are 44px tall; keep vertical padding so they don't touch the header
  // border
  @include forTouch {
    padding-block: 6px;
  }
}

.container-title {
  font-size: 15px;
  font-weight: 600;
  // The card title must not be lighter than the body text (inverted hierarchy): use the
  // primary text color and distinguish by weight
  color: var(--color-text);
}

.container-body {
  padding: 12px 14px;
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 14px;
  transition:
    background-color var(--transition-normal),
    color var(--transition-normal);

  &--flush {
    padding: 0;
  }
}

.container-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: 10px 14px;
  border-top: 1px solid var(--color-border);
  background: var(--color-surface);
}
</style>
