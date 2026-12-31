<script lang="ts" setup>
import { CirclePlus, Cog, Languages } from '@lucide/vue';
import type { Component } from 'vue';
import AbMenu from './basic/ab-menu.vue';
import type { AbMenuItem } from './basic/ab-menu.vue';
import type { Languages as Locale } from '@/hooks/useMyI18n';

const { running = false, items } = defineProps<{
  running: boolean;
  items: {
    id: number;
    icon: Component;
    label: string | (() => string);
    handle?: () => void | Promise<void>;
  }[];
}>();

defineEmits<{
  (e: 'clickAdd'): void;
}>();

const { lang } = useMyI18n();

const languages: [Locale, string][] = [
  ['en', 'English'],
  ['ar', 'العربية'],
  ['zh-CN', '简体中文'],
];
const languageItems = computed<AbMenuItem[]>(() =>
  languages.map(([key, label]) => ({
    key,
    label,
    disabled: lang.value === key,
    handler: () => {
      lang.value = key;
    },
  }))
);

// The system menu reuses ab-menu (naive-ui NDropdown)
const menuItems = computed<AbMenuItem[]>(() =>
  items.map((i) => ({
    key: i.id,
    label: i.label,
    icon: i.icon,
    handler: i.handle,
  }))
);
</script>

<template>
  <div class="status-bar">
    <div class="status-bar-actions">
      <AbMenu :items="languageItems" align="right">
        <template #trigger>
          <button class="status-bar-btn" :aria-label="$t('common.language')">
            <Languages :size="18" />
          </button>
        </template>
      </AbMenu>

      <button
        class="status-bar-btn"
        aria-label="Add RSS subscription"
        @click="() => $emit('clickAdd')"
      >
        <CirclePlus :size="18" />
      </button>

      <AbMenu :items="menuItems" align="right">
        <template #trigger>
          <button class="status-bar-btn" aria-label="System menu">
            <Cog :size="18" />
          </button>
        </template>
      </AbMenu>

      <ab-status :state="running ? 'running' : 'stopped'" />
    </div>
  </div>
</template>

<style lang="scss" scoped>
.status-bar {
  position: relative;
}

.status-bar-actions {
  display: flex;
  align-items: center;
  gap: 2px;
  font-size: 18px;
}

.status-bar-btn {
  cursor: pointer;
  user-select: none;
  color: var(--color-text-secondary);
  transition:
    color var(--transition-fast),
    background-color var(--transition-fast);
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  // Ensure minimum touch target
  min-width: 36px;
  min-height: 36px;
  padding: 6px;
  border-radius: var(--radius-sm);

  // Transparent background — a full 44px hit area costs nothing visually.
  // Enlarge the hit area on touch only; pointer devices on desktop keep the compact
  // 36px layout.
  @include forTouch {
    min-width: var(--touch-target);
    min-height: var(--touch-target);
  }

  // Matches ab-icon-button ghost: state is expressed only by background and ink color
  &:hover {
    background: var(--color-surface-2);
    color: var(--color-text);
  }

  &:focus-visible {
    outline: 2px solid var(--color-primary);
    outline-offset: 2px;
  }
}
</style>
