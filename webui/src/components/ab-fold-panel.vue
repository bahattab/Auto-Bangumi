<script lang="ts" setup>
import { ChevronDown } from '@lucide/vue';
import { NCollapse, NCollapseItem } from 'naive-ui';

// Fold panel v2: naive-ui NCollapse handles expanded state and the height animation
// (under reduced-motion the global rule switches instantly).
// The NCollapse header is a div without semantics; the focusable button and
// aria-expanded come from the slot;
// the click bubbles to naive-ui's header to toggle. The body stays mounted
// (display-directive="show").
// The body is a region named by the title, and the button points to it with
// aria-controls (headlessui used to provide this automatically).
const { title = 'title', defaultOpen = true } = defineProps<{
  title: string;
  defaultOpen?: boolean;
}>();

const id = useId();
</script>

<template>
  <NCollapse
    class="fold-panel"
    display-directive="show"
    :default-expanded-names="defaultOpen ? ['panel'] : []"
  >
    <NCollapseItem name="panel">
      <template #header="{ collapsed }">
        <button
          :id="`${id}-header`"
          type="button"
          class="fold-panel-header"
          :class="{ 'fold-panel-header--open': !collapsed }"
          :aria-expanded="!collapsed"
          :aria-controls="`${id}-body`"
        >
          <div class="fold-panel-title">
            {{ title }}
          </div>
          <slot name="extra" />
          <ChevronDown
            class="fold-panel-chevron"
            :class="{ 'fold-panel-chevron--open': !collapsed }"
            :size="14"
          />
        </button>
      </template>
      <template #arrow>
        <span />
      </template>

      <div
        :id="`${id}-body`"
        class="fold-panel-body"
        role="region"
        :aria-labelledby="`${id}-header`"
      >
        <slot />
      </div>
    </NCollapseItem>
  </NCollapse>
</template>

<style lang="scss" scoped>
.fold-panel {
  border-radius: var(--radius-md);
  border: 1px solid var(--color-border);
  transition: border-color var(--transition-normal);
  min-width: 0; // Allow panel to shrink below content size
  max-width: 100%;
  overflow: hidden;
}

.fold-panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  padding: 0 14px;
  height: 34px;
  background: transparent;
  color: var(--color-text-secondary);
  border: none;
  border-bottom: 1px solid transparent;
  cursor: pointer;
  transition:
    color var(--transition-normal),
    border-color var(--transition-normal);

  @include forTouch {
    height: var(--touch-target);
  }

  &:hover {
    color: var(--color-text);
  }

  &:focus-visible {
    outline: 2px solid var(--color-primary);
    outline-offset: -2px;
    border-radius: var(--radius-sm);
  }

  &--open {
    border-bottom-color: var(--color-border);
  }
}

.fold-panel-title {
  flex: 1;
  text-align: start;
  font-size: 15px;
  font-weight: 600;
}

.fold-panel-chevron {
  flex-shrink: 0;
  transition: transform var(--transition-normal);

  &--open {
    transform: rotate(180deg);
  }
}

// naive-ui's arrow and body top padding are unused: the arrow is drawn inside the
// button and the body sets its own spacing
.fold-panel :deep(.n-collapse-item-arrow) {
  display: none;
}

// naive-ui's selector carries three ancestor classes; spell them all out to override it
.fold-panel
  :deep(
    .n-collapse-item
      .n-collapse-item__content-wrapper
      .n-collapse-item__content-inner
  ) {
  padding-top: 0;
}

.fold-panel-body {
  background: var(--color-surface);
  padding: 12px 14px;
  font-size: 14px;
  color: var(--color-text);
  overflow-x: hidden;
  transition:
    background-color var(--transition-normal),
    color var(--transition-normal);
}

@media (prefers-reduced-motion: reduce) {
  .fold-panel-chevron {
    transition: none;
  }
}
</style>
