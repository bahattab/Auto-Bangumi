<script lang="ts" setup>
import { cloneVNode, h } from 'vue';
import type { Component, VNode } from 'vue';
import { NDropdown } from 'naive-ui';
import type { DropdownOption } from 'naive-ui';

export interface AbMenuItem {
  key?: string | number;
  label: string | (() => string);
  icon?: Component;
  danger?: boolean;
  disabled?: boolean;
  handler?: () => void | Promise<void>;
}

// Dropdown menu: naive-ui NDropdown handles positioning and keyboard navigation
// (arrows/Enter/Esc);
// the trigger goes in the #trigger slot. NDropdown emits no aria and doesn't move
// focus, so this adds
// the menu/menuitem roles and the trigger's aria-haspopup/aria-expanded, moves focus
// to the menu container on open, and points aria-activedescendant at the highlighted
// item so screen readers can announce it.
const { items, align = 'left' } = defineProps<{
  items: AbMenuItem[];
  /** Which edge of the menu aligns with the trigger */
  align?: 'left' | 'right';
}>();

const emit = defineEmits<{ select: [item: AbMenuItem] }>();

const slots = defineSlots<{ trigger: () => VNode[] }>();

const open = ref(false);
const listId = useId();
const activeId = ref<string>();

const options = computed<DropdownOption[]>(() =>
  items.map((item, index) => ({
    key: item.key ?? index,
    label: item.label,
    disabled: item.disabled,
    icon: item.icon && (() => h(item.icon!, { size: 15 })),
    props: {
      id: `${listId}-${item.key ?? index}`,
      role: 'menuitem',
      'aria-disabled': item.disabled || undefined,
      class: item.danger ? 'ab-menu-item--danger' : undefined,
    },
  }))
);

function Trigger() {
  return cloneVNode(slots.trigger()[0], {
    'aria-haspopup': 'menu',
    'aria-expanded': open.value,
  });
}

// NDropdown doesn't expose the highlighted item; it can only be read from its --pending
// class
let observer: MutationObserver | undefined;
let opener: HTMLElement | null = null;

watch(open, async (isOpen) => {
  observer?.disconnect();
  activeId.value = undefined;
  const list = document.getElementById(listId);
  if (!isOpen) {
    // If focus is still in the closing menu or has fallen to body, return it to the
    // trigger
    const focused = document.activeElement;
    if (focused === document.body || list?.contains(focused)) opener?.focus();
    return;
  }
  opener = document.activeElement as HTMLElement | null;
  await nextTick();
  const menu = document.getElementById(listId);
  if (!menu) return;
  menu.focus({ preventScroll: true });
  observer = new MutationObserver(() => {
    activeId.value =
      menu.querySelector('.n-dropdown-option-body--pending')?.id || undefined;
  });
  observer.observe(menu, {
    subtree: true,
    attributes: true,
    attributeFilter: ['class'],
  });
});

onBeforeUnmount(() => observer?.disconnect());

function onSelect(key: string | number) {
  const item = items.find((entry, index) => (entry.key ?? index) === key);
  if (!item || item.disabled) return;
  item.handler?.();
  emit('select', item);
}
</script>

<template>
  <NDropdown
    trigger="click"
    :show="open"
    :options="options"
    :placement="align === 'right' ? 'bottom-end' : 'bottom-start'"
    :menu-props="
      () => ({
        id: listId,
        class: 'ab-menu-list',
        role: 'menu',
        tabindex: -1,
        'aria-activedescendant': activeId,
      })
    "
    @update:show="open = $event"
    @select="onSelect"
  >
    <Trigger />
  </NDropdown>
</template>

<!-- Not scoped: menu items are rendered and teleported to body by NDropdown, so scoped
     selectors can't reach them.
     Override naive-ui's color variables so the hover state also stays in the danger
     color. -->
<style lang="scss">
.ab-menu-item--danger {
  --n-option-text-color: var(--color-danger);
  --n-option-text-color-hover: var(--color-danger);
  --n-prefix-color: var(--color-danger);
}

.ab-menu-list {
  min-width: 180px;

  // Focus is on the container only for aria-activedescendant; the highlighted item
  // already marks the current one
  &:focus {
    outline: none;
  }

  // Enlarge the hit area on touch, matching the old menu
  @include forTouch {
    .n-dropdown-option-body {
      --n-option-height: var(--touch-target);
    }
  }
}
</style>
