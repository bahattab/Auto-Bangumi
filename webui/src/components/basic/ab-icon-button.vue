<script lang="ts" setup>
// Icon button: label is required (used as aria-label); hit area ≥ 44px on touch.
const {
  size = 'md',
  variant = 'ghost',
  round = false,
  disabled = false,
} = defineProps<{
  /** Accessible name for the text-less button (required) */
  label: string;
  size?: 'sm' | 'md';
  /** solid: primary fill (for the main action on cards); round: circular */
  variant?: 'ghost' | 'solid';
  round?: boolean;
  disabled?: boolean;
}>();

const emit = defineEmits<{ click: [event: MouseEvent] }>();

function onClick(event: MouseEvent) {
  if (disabled) return;
  emit('click', event);
}
</script>

<template>
  <button
    class="ab-icon-btn"
    :class="[
      `ab-icon-btn--${size}`,
      `ab-icon-btn--${variant}`,
      round && 'ab-icon-btn--round',
    ]"
    type="button"
    :aria-label="label"
    :title="label"
    :disabled="disabled"
    @click="onClick"
  >
    <slot />
  </button>
</template>

<style lang="scss" scoped>
.ab-icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--color-text-secondary);
  cursor: pointer;
  transition:
    background-color var(--transition-fast),
    color var(--transition-fast);

  &:hover:not(:disabled) {
    background: var(--color-surface-2);
    color: var(--color-text);
  }

  &:focus-visible {
    outline: 2px solid var(--color-primary);
    outline-offset: 2px;
  }

  &:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }

  &--md {
    width: 32px;
    height: 32px;
    font-size: 17px;

    @include forTouch {
      width: var(--touch-target);
      height: var(--touch-target);
    }
  }

  &--sm {
    width: 26px;
    height: 26px;
    font-size: 14px;

    @include forTouch {
      width: 36px;
      height: 36px;
    }
  }

  &--solid {
    background: var(--color-primary);
    color: var(--color-white);

    &:hover:not(:disabled) {
      background: var(--color-primary-hover);
      color: var(--color-white);
    }
  }

  &--round {
    border-radius: var(--radius-full);
  }
}
</style>
