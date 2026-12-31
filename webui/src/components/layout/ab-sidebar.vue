<script lang="ts" setup>
import {
  Calendar,
  CirclePlay,
  Download,
  House,
  LayoutGrid,
  LogOut,
  Moon,
  PanelLeftOpen,
  Puzzle,
  Rss,
  ScrollText,
  Settings,
  Sun,
} from '@lucide/vue';
import { slotTitle, usePluginPages } from '@/hooks/usePluginUi';

const props = withDefaults(
  defineProps<{
    open?: boolean;
  }>(),
  {
    open: false,
  }
);

const { t, lang } = useMyI18n();
const { logout } = useAuth();
const route = useRoute();
const { isMobile, isTablet, isMobileOrTablet } = useBreakpointQuery();
const { isDark, toggle: toggleDark } = useDarkMode();

const show = ref(props.open);
const toggle = () => (show.value = !show.value);

const items = [
  {
    id: 1,
    icon: House,
    label: () => t('sidebar.homepage'),
    path: '/bangumi',
  },
  {
    id: 2,
    icon: Calendar,
    label: () => t('sidebar.calendar'),
    path: '/calendar',
  },
  {
    id: 3,
    icon: Rss,
    label: () => t('sidebar.rss'),
    path: '/rss',
  },
  {
    id: 4,
    icon: CirclePlay,
    label: () => t('sidebar.player'),
    path: '/player',
  },
  {
    id: 5,
    icon: Download,
    label: () => t('sidebar.downloader'),
    path: '/downloader',
    hidden: localStorage.getItem('enable_downloader_iframe') !== '1',
  },
  {
    id: 6,
    icon: ScrollText,
    label: () => t('sidebar.log'),
    path: '/log',
  },
  {
    id: 8,
    icon: LayoutGrid,
    label: () => t('sidebar.market'),
    path: '/market',
  },
  {
    id: 7,
    icon: Settings,
    label: () => t('sidebar.config'),
    path: '/config',
  },
];

// Child routes (e.g. /market/:id) also highlight their parent entry
function isActive(path: string) {
  return route.path === path || route.path.startsWith(`${path}/`);
}

// Pages provided by plugins through the page mount point, placed before settings
const pageSlots = usePluginPages();
const navItems = computed(() => {
  const pluginItems = pageSlots.value.map((ui, index) => ({
    id: 100 + index,
    icon: Puzzle,
    label: () => slotTitle(ui, lang.value === 'zh-CN' ? 'zh-CN' : 'en-US'),
    path: `/plugins/${encodeURIComponent(ui.plugin_id)}`,
    hidden: false,
  }));
  return [...items.slice(0, -1), ...pluginItems, items[items.length - 1]];
});

function Exit() {
  return h(
    'button',
    {
      type: 'button',
      'aria-label': t('sidebar.logout'),
      class: [
        'sidebar-item sidebar-item--action',
        isMobileOrTablet.value ? 'h-40' : '',
      ],
      onClick: logout,
    },
    [
      h(LogOut, { size: 20 }),
      !isMobileOrTablet.value &&
        h('div', { class: 'sidebar-item-label' }, t('sidebar.logout')),
    ]
  );
}
</script>

<template>
  <media-query>
    <div
      class="sidebar"
      :class="[show ? 'sidebar--expanded' : 'sidebar--collapsed']"
    >
      <div class="sidebar-inner">
        <!-- Toggle header -->
        <button
          class="sidebar-header"
          :aria-label="show ? 'Collapse sidebar' : 'Expand sidebar'"
          :aria-expanded="show"
          @click="toggle"
        >
          <div class="sidebar-title">
            {{ $t('sidebar.title') }}
          </div>
          <PanelLeftOpen
            :size="20"
            class="sidebar-toggle-icon"
            :class="[show && 'sidebar-toggle-icon--open']"
          />
        </button>

        <!-- Navigation -->
        <nav class="sidebar-nav">
          <RouterLink
            v-for="i in navItems"
            :key="i.id"
            :to="i.path"
            replace
            :title="i.label()"
            class="sidebar-item"
            :class="[
              isActive(i.path) && 'sidebar-item--active',
              i.hidden && 'hidden',
            ]"
          >
            <Component :is="i.icon" :size="20" />
            <div class="sidebar-item-label">
              {{ i.label() }}
            </div>
          </RouterLink>
        </nav>

        <!-- Bottom actions -->
        <div class="sidebar-footer">
          <button
            class="sidebar-item sidebar-item--action sidebar-item--theme"
            :title="isDark ? $t('theme.light') : $t('theme.dark')"
            @click="toggleDark"
          >
            <Moon v-if="!isDark" :size="20" />
            <Sun v-else :size="20" />
            <div class="sidebar-item-label">
              {{ isDark ? $t('theme.light') : $t('theme.dark') }}
            </div>
          </button>
          <Exit />
        </div>
      </div>
    </div>

    <!-- Tablet: mini sidebar (icons only, no toggle) -->
    <template #tablet>
      <div class="sidebar sidebar--collapsed sidebar--tablet">
        <div class="sidebar-inner">
          <nav class="sidebar-nav">
            <RouterLink
              v-for="i in navItems"
              :key="i.id"
              :to="i.path"
              replace
              :title="i.label()"
              class="sidebar-item"
              :class="[
                isActive(i.path) && 'sidebar-item--active',
                i.hidden && 'hidden',
              ]"
            >
              <Component :is="i.icon" :size="20" />
            </RouterLink>
          </nav>

          <div class="sidebar-footer">
            <button
              class="sidebar-item sidebar-item--action sidebar-item--theme"
              :title="isDark ? $t('theme.light') : $t('theme.dark')"
              :aria-label="isDark ? $t('theme.light') : $t('theme.dark')"
              @click="toggleDark"
            >
              <Moon v-if="!isDark" :size="20" />
              <Sun v-else :size="20" />
            </button>
            <Exit />
          </div>
        </div>
      </div>
    </template>

    <!-- Mobile: enhanced bottom navigation with labels -->
    <template #mobile>
      <ab-mobile-nav />
    </template>
  </media-query>
</template>

<style lang="scss" scoped>
.sidebar {
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
  transition:
    width var(--transition-normal),
    background-color var(--transition-normal),
    border-color var(--transition-normal);
  overflow: hidden;

  &--expanded {
    width: 200px;
  }

  &--collapsed {
    width: 64px;
  }
}

.sidebar-inner {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: 100%;
  overflow: hidden;
}

.sidebar-header {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 52px;
  padding: 0 20px;
  cursor: pointer;
  position: relative;
  border: none;
  border-bottom: 1px solid var(--color-border);
  background: transparent;
  transition:
    border-color var(--transition-normal),
    background-color var(--transition-fast);

  &:hover {
    background: var(--color-surface-hover);
  }
}

.sidebar-title {
  font-size: 18px;
  font-weight: 600;
  color: var(--color-text);
  white-space: nowrap;
}

// Labels are always rendered: they fade out quickly first on collapse, and fade in only
// after the width is past half on expand, so no half-cut text shows during the
// transition.
// :deep is used because Exit is a render function and its children don't carry this
// component's scope attribute.
.sidebar {
  :deep(.sidebar-title),
  :deep(.sidebar-item-label) {
    min-width: 0;
    overflow: hidden;
    text-overflow: clip;
    transition: opacity var(--transition-fast) 100ms;
  }

  &--collapsed :deep(.sidebar-title),
  &--collapsed :deep(.sidebar-item-label) {
    opacity: 0;
    transition: opacity 100ms ease-in;
  }
}

.sidebar-toggle-icon {
  position: absolute;
  inset-inline-start: 20px;
  color: var(--color-text-secondary);
  transition: transform var(--transition-normal);

  &--open {
    transform: rotate(180deg);
  }
}

.sidebar-nav {
  display: flex;
  flex-direction: column;
  padding: 8px;
  gap: 2px;
  flex: 1;
  overflow-y: auto;
}

.sidebar-item {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: var(--touch-target);
  padding: 10px 14px;
  border: none;
  border-radius: var(--radius-md);
  background: transparent;
  font: inherit;
  cursor: pointer;
  user-select: none;
  color: var(--color-text-secondary);
  text-decoration: none;
  transition:
    color var(--transition-fast),
    background-color var(--transition-fast);
  white-space: nowrap;

  // Hover uses a neutral color; purple is reserved for the current page
  &:hover {
    color: var(--color-text);
    background: var(--color-surface-2);
  }

  &:focus-visible {
    outline: 2px solid var(--color-primary);
    outline-offset: -2px;
  }

  &--active,
  &--active:hover {
    color: var(--color-primary);
    background: var(--color-primary-light);
    font-weight: 500;
  }

  &--action {
    color: var(--color-text-muted);
    border: none;
    background: transparent;
    width: 100%;
    font: inherit;

    &:hover {
      color: var(--color-danger);
      background: color-mix(in srgb, var(--color-danger) 8%, transparent);
    }

    &:focus-visible {
      outline-color: var(--color-danger);
    }
  }

  &--theme:hover {
    color: var(--color-text);
    background: var(--color-surface-2);
  }
}

.sidebar-item {
  // Keep the icon from being squeezed while the label narrows
  :deep(svg) {
    flex-shrink: 0;
  }

  :deep(.sidebar-item-label) {
    font-size: 14px;
  }
}

.sidebar-footer {
  display: flex;
  flex-direction: column;
  padding: 8px;
  gap: 2px;
  border-top: 1px solid var(--color-border);
  margin-top: auto;
  transition: border-color var(--transition-normal);
}

// Tablet: fixed mini sidebar
.sidebar--tablet {
  width: 56px;

  .sidebar-nav {
    padding: 4px;
  }

  .sidebar-item {
    justify-content: center;
    padding: 10px;
  }

  .sidebar-footer {
    padding: 4px;
  }
}
</style>
