<script lang="ts" setup>
import { ChevronLeft } from '@lucide/vue';
import MarketConfirm from '@/components/market/market-confirm.vue';
import type { ApiError } from '#/api';
import type { CatalogEntry, PluginInfo } from '#/plugins';
import { apiPlugins } from '@/api/plugins';
import { pluginSetVersion, refreshPluginState } from '@/hooks/usePluginRefresh';
import { idLabel } from '@/utils/id-label';
import { renderMarkdown } from '@/utils/markdown';
import {
  MARKET_CATEGORIES,
  MARKET_STATES,
  type MarketCategory,
  type MarketState,
  categoryCounts,
  entryState,
  filterEntries,
  readCachedCatalog,
  sourceUrl,
  writeCachedCatalog,
} from '@/utils/plugin-market';
import { relativeTime } from '@/utils/relative-time';

const { tr, trMarkdown } = useTranslator();
definePage({
  name: 'Market',
});

const { t, lang } = useMyI18n();
const message = useMessage();
const route = useRoute();
const router = useRouter();
const { isMobile } = useBreakpointQuery();

// Catalog: written to localStorage after a successful fetch; when unreachable, show the last one (stale)
// and disable install/update. error null = last fetch succeeded, '' = failed but the backend gave no reason.
const catalog = ref<CatalogEntry[] | null>(null);
const fetchedAt = ref(0);
const loading = ref(false);
const error = ref<string | null>(null);
const stale = computed(() => error.value !== null && catalog.value !== null);

const installed = ref<PluginInfo[]>([]);

async function loadCatalog() {
  loading.value = true;
  try {
    const entries = await apiPlugins.catalog();
    catalog.value = entries;
    fetchedAt.value = Date.now();
    error.value = null;
    writeCachedCatalog({ entries, fetchedAt: fetchedAt.value });
  } catch (e) {
    // The axios interceptor normalizes failures into ApiError; the backend reason is in detail
    error.value = (e as ApiError).detail ?? '';
    const cached = catalog.value ? null : readCachedCatalog();
    if (cached) {
      catalog.value = cached.entries;
      fetchedAt.value = cached.fetchedAt;
    }
  } finally {
    loading.value = false;
  }
}

async function loadInstalled() {
  try {
    installed.value = (await apiPlugins.list()).plugins;
  } catch {
    // Only for the permission comparison in the update confirmation; on failure treat as "no old permissions", so new ones all need confirming
  }
}

onMounted(() => Promise.all([loadCatalog(), loadInstalled()]));

// The page is KeepAlive cached: after plugins change on other pages (e.g. settings), re-fetch catalog and install state on re-entry
let seenVersion = pluginSetVersion.value;
onActivated(async () => {
  const version = pluginSetVersion.value;
  if (seenVersion === version) return;
  await Promise.all([loadCatalog(), loadInstalled()]);
  // On failure, retry on next entry
  if (error.value === null) seenVersion = version;
});

// Refresh relative times every minute
const now = ref(Date.now());
useIntervalFn(() => (now.value = Date.now()), 60_000);
const updatedText = computed(() =>
  relativeTime(t, fetchedAt.value, Math.max(now.value, fetchedAt.value))
);
const cachedAt = computed(() =>
  new Date(fetchedAt.value).toLocaleString(lang.value, {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
);

// Filters (category and status values come from the options below; the model type is string)
const query = ref('');
const category = ref<string>('all');
const state = ref<string>('all');
const filter = computed(() => ({
  query: query.value,
  category: category.value as MarketCategory | 'all',
  state: state.value as MarketState | 'all',
}));

const counts = computed(() =>
  categoryCounts(catalog.value ?? [], filter.value)
);
const categoryOptions = computed(() => [
  {
    value: 'all',
    label: `${t('market.category_all')} ${counts.value.all}`,
  },
  ...MARKET_CATEGORIES.filter(
    (c) => counts.value[c] > 0 || c === category.value
  ).map((c) => ({
    value: c,
    label: `${t(`market.category.${c}`)} ${counts.value[c]}`,
  })),
]);
const stateOptions = computed(() => [
  { value: 'all', label: t('market.state_all') },
  ...MARKET_STATES.map((s) => ({ value: s, label: t(`market.state.${s}`) })),
]);

const visible = computed(() =>
  filterEntries(catalog.value ?? [], filter.value)
);

function resetFilters() {
  query.value = '';
  category.value = 'all';
  state.value = 'all';
}

// Selected item: /market/:id; on desktop without an id, show the first list item
// While fading out, useRoute() is already the next route (e.g. /plugins/:id also uses id):
// read the param only while this route is active, otherwise keep the previous value
const routeId = computed<string | undefined>((prev) =>
  route.name === 'Market'
    ? (route.params as Record<string, string | undefined>).id
    : prev
);
const selected = computed(() => {
  const list = catalog.value ?? [];
  if (routeId.value) return list.find((e) => e.id === routeId.value) ?? null;
  return isMobile.value ? null : (visible.value[0] ?? null);
});
const showDetail = computed(() => isMobile.value && Boolean(routeId.value));

const confirming = ref(false);
// Switching plugin, or a refreshed catalog entry (version and permissions may differ), restarts the confirmation
watch(selected, () => (confirming.value = false));

// Go back if the previous history entry is the list (keeps scroll position), otherwise go straight to the list:
// on desktop, picking a plugin uses replace, so after narrowing the previous entry may be another page
function back() {
  const prev = (window.history.state as { back?: unknown } | null)?.back;
  if (prev === '/market') router.back();
  else router.replace('/market');
}

function stateLabel(entry: CatalogEntry) {
  const s = entryState(entry);
  return s === 'update'
    ? t('market.update_from', { version: entry.installed_version })
    : t(`market.state.${s}`);
}

const installedPermissions = computed(
  () =>
    installed.value.find((p) => p.id === selected.value?.id)?.permissions ?? []
);

const primaryLabel = computed(() =>
  selected.value
    ? t(
        {
          available: 'market.install',
          update: 'market.update',
          installed: 'market.state.installed',
        }[entryState(selected.value)]
      )
    : ''
);
// Already latest, or the catalog is unreachable (install needs network)
const primaryDisabled = computed(
  () =>
    !selected.value || entryState(selected.value) === 'installed' || stale.value
);

const readme = computed(() =>
  selected.value?.readme
    ? renderMarkdown(trMarkdown(selected.value.readme))
    : ''
);

// Install/update
const busy = ref(false);

async function install(entry: CatalogEntry) {
  const name = tr(entry.name) || entry.id;
  const updating = entry.installed_version !== null;
  busy.value = true;
  try {
    installed.value = (
      await apiPlugins.install(entry.id, entry.version)
    ).plugins;
  } catch {
    // The backend's specific reason (e.g. signature check failure) is reported separately by the axios interceptor
    message.error(
      t(updating ? 'market.update_failed' : 'market.install_failed', { name })
    );
    busy.value = false;
    return;
  }
  message.success(
    updating
      ? t('market.update_success', { name, version: entry.version })
      : t('market.install_success', { name })
  );
  entry.installed_version = entry.version;
  confirming.value = false;
  busy.value = false;
  await refreshPluginState();
  seenVersion = pluginSetVersion.value;
}

function pointLabel(id: string) {
  return idLabel(t, 'config.plugins_set.point_labels', id);
}

function permissionLabel(id: string) {
  return idLabel(t, 'config.plugins_set.permission_labels', id);
}
</script>

<template>
  <div class="market" :class="{ 'market--detail': showDetail }">
    <!-- Phone: the detail is its own screen with a back button on top -->
    <header v-if="showDetail" class="market__bar">
      <ab-icon-button :label="$t('market.back')" @click="back">
        <ChevronLeft :size="20" />
      </ab-icon-button>
      <h1
        class="market__bar-title"
        :title="selected ? tr(selected.name) || selected.id : undefined"
      >
        {{ selected ? tr(selected.name) || selected.id : $t('market.title') }}
      </h1>
    </header>

    <template v-else>
      <!-- Desktop: search | status | catalog state; phone: title | catalog state, then search | status -->
      <header class="market__top">
        <h1 v-if="isMobile" class="market__title">
          {{ $t('market.title') }}
        </h1>
        <div class="market__meta">
          <span
            v-if="catalog && !stale"
            class="market__verified"
            :title="$t('market.catalog_verified')"
          >
            <span class="mark mark--installed" aria-hidden="true" />
            <span class="market__verified-text"
              >{{ $t('market.catalog_verified') }} ·</span
            >
            <span class="market__time">{{
              $t('market.updated', { time: updatedText })
            }}</span>
          </span>
          <ab-button
            size="sm"
            variant="ghost"
            :loading="loading"
            @click="loadCatalog"
          >
            {{ $t('market.refresh') }}
          </ab-button>
        </div>
        <ab-input
          v-model="query"
          clearable
          class="market__search"
          :placeholder="$t('market.search')"
          :aria-label="$t('market.search')"
        />
        <ab-select
          v-model="state"
          class="market__state"
          :options="stateOptions"
          :consistent-menu-width="false"
          :aria-label="$t('market.state_filter')"
        />
        <ab-segmented
          v-if="catalog?.length"
          v-model:value="category"
          size="sm"
          class="market__tabs"
          :options="categoryOptions"
          :aria-label="$t('market.categories')"
        />
        <!-- First load: reserve the category tabs' height so content does not shift down when it appears -->
        <div
          v-else-if="!catalog && loading"
          class="market__tabs market__tabs--placeholder"
          aria-hidden="true"
        />
      </header>
    </template>

    <ab-alert v-if="stale" type="warning" :title="$t('market.stale_lead')">
      {{ $t('market.stale', { time: cachedAt }) }}
      <span v-if="error" class="market__error">{{ error }}</span>
      <template #action>
        <ab-button size="sm" :loading="loading" @click="loadCatalog">
          {{ $t('market.retry') }}
        </ab-button>
      </template>
    </ab-alert>

    <!-- Skeleton shaped like the final list + detail two-column layout -->
    <div v-if="!catalog && loading" class="market__panes">
      <div class="market__list">
        <ab-skeleton preset="row" :count="6" />
      </div>
      <div v-if="!isMobile" class="market__detail">
        <ab-skeleton preset="lines" :count="4" />
      </div>
    </div>

    <ab-empty
      v-else-if="!catalog && error !== null"
      :title="$t('market.load_failed')"
      :description="$t('market.load_failed_hint')"
    >
      <template #action>
        <p v-if="error" class="market__error">
          {{ error }}
        </p>
        <ab-button size="sm" :loading="loading" @click="loadCatalog">
          {{ $t('market.retry') }}
        </ab-button>
      </template>
    </ab-empty>

    <!-- Empty list and no selected plugin: a standalone left-aligned empty state, not inside the two columns.
         With an id in the route keep two columns, so the detail and an in-progress install confirmation do not vanish -->
    <template v-else-if="catalog && !visible.length && !routeId">
      <ab-empty
        v-if="query.trim()"
        :title="$t('market.no_match', { query: query.trim() })"
      >
        <template #action>
          <ab-button size="sm" variant="ghost" @click="query = ''">
            {{ $t('market.clear_search') }}
          </ab-button>
        </template>
      </ab-empty>
      <ab-empty
        v-else-if="catalog.length"
        :title="$t('market.no_filter_match')"
      >
        <template #action>
          <ab-button size="sm" variant="ghost" @click="resetFilters">
            {{ $t('market.show_all') }}
          </ab-button>
        </template>
      </ab-empty>
      <ab-empty v-else :title="$t('market.empty')" />
    </template>

    <div v-else-if="catalog" class="market__panes">
      <!-- On phones, returning from the detail remounts the list via v-if: same fade-and-rise as entering the detail;
           no appear, so arriving from another page only uses the route transition -->
      <Transition name="market-pane">
        <nav
          v-if="!showDetail"
          class="market__list"
          :aria-label="$t('market.list_label')"
        >
          <RouterLink
            v-for="entry in visible"
            :key="entry.id"
            :to="`/market/${encodeURIComponent(entry.id)}`"
            :replace="!isMobile"
            class="row"
            :class="{ 'row--on': !isMobile && selected?.id === entry.id }"
            :aria-current="
              !isMobile && selected?.id === entry.id ? 'true' : undefined
            "
          >
            <span class="row__name">{{ tr(entry.name) || entry.id }}</span>
            <span class="row__version" :title="entry.version">{{
              entry.version
            }}</span>
            <span class="row__state">
              <span
                class="mark"
                :class="`mark--${entryState(entry)}`"
                aria-hidden="true"
              />
              {{ stateLabel(entry) }}
            </span>
            <span class="row__author">{{ entry.authors.join(', ') }}</span>
          </RouterLink>
          <ab-empty
            v-if="!visible.length"
            :title="
              query.trim()
                ? $t('market.no_match', { query: query.trim() })
                : $t('market.no_filter_match')
            "
          />
        </nav>
      </Transition>

      <section
        v-if="selected && (!isMobile || showDetail)"
        :key="confirming ? 'confirm' : selected.id"
        class="market__detail"
      >
        <MarketConfirm
          v-if="confirming"
          :key="selected.id"
          :entry="selected"
          :installed-permissions="installedPermissions"
          :busy="busy"
          @back="confirming = false"
          @confirm="install(selected)"
        />

        <template v-else>
          <header class="detail__head">
            <div class="detail__heading">
              <h2 v-if="!isMobile" class="detail__title">
                {{ tr(selected.name) || selected.id }}
              </h2>
              <p v-if="selected.description" class="detail__desc">
                {{ tr(selected.description) }}
              </p>
            </div>
            <ab-button
              v-if="!isMobile"
              variant="primary"
              :disabled="primaryDisabled"
              @click="confirming = true"
            >
              {{ primaryLabel }}
            </ab-button>
          </header>

          <dl class="detail__kv">
            <dt>{{ $t('market.version') }}</dt>
            <dd class="detail__mono">
              {{
                selected.sdk
                  ? $t('market.version_sdk', {
                      version: selected.version,
                      sdk: selected.sdk,
                    })
                  : selected.version
              }}
            </dd>

            <template v-if="selected.authors.length">
              <dt>{{ $t('market.authors') }}</dt>
              <dd>{{ selected.authors.join(', ') }}</dd>
            </template>

            <template v-if="selected.repo && selected.commit">
              <dt>{{ $t('market.source') }}</dt>
              <dd>
                <a
                  class="detail__link"
                  :href="sourceUrl(selected)"
                  target="_blank"
                  rel="noopener noreferrer"
                  >{{ selected.repo }}@{{ selected.commit.slice(0, 7) }}
                  <span aria-hidden="true">↗</span></a
                >
              </dd>
            </template>

            <dt>{{ $t('market.extension_points') }}</dt>
            <dd class="detail__tags">
              <!-- ab-tag's title is its text content; the raw id tooltip goes on the outer element -->
              <span
                v-for="id in selected.extension_points"
                :key="id"
                :title="id"
              >
                <ab-tag>{{ pointLabel(id) }}</ab-tag>
              </span>
              <span
                v-if="!selected.extension_points.length"
                class="detail__muted"
              >
                {{ $t('market.none') }}
              </span>
            </dd>

            <dt>{{ $t('market.permissions') }}</dt>
            <dd class="detail__tags">
              <span v-for="id in selected.permissions" :key="id" :title="id">
                <ab-tag>{{ permissionLabel(id) }}</ab-tag>
              </span>
              <span v-if="!selected.permissions.length" class="detail__muted">
                {{ $t('market.none') }}
              </span>
            </dd>

            <dt>{{ $t('market.frontend') }}</dt>
            <dd>{{ selected.has_web ? $t('market.yes') : $t('market.no') }}</dd>
          </dl>

          <!-- renderMarkdown escapes all HTML first and emits only allow-listed tags and http(s) links -->
          <article v-if="readme" class="readme" v-html="readme" />

          <div v-if="isMobile" class="detail__sticky">
            <ab-button
              variant="primary"
              block
              :disabled="primaryDisabled"
              @click="confirming = true"
            >
              {{ primaryLabel }}
            </ab-button>
          </div>
        </template>
      </section>

      <section
        v-else-if="routeId && (!isMobile || showDetail)"
        class="market__detail"
      >
        <ab-empty :title="$t('market.not_found')" :description="routeId">
          <template #action>
            <ab-button size="sm" variant="ghost" @click="back">
              {{ $t('market.back') }}
            </ab-button>
          </template>
        </ab-empty>
      </section>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.market {
  display: flex;
  flex-direction: column;
  flex-grow: 1;
  gap: 12px;
  min-height: 0;
  overflow: auto;
}

.market__tabs {
  grid-area: tabs;
  // Same as when outside the header: 12px from the search row (header row gap 8px)
  margin-top: 4px;

  @include forMobile {
    max-width: 100%;
    overflow-x: auto;
    scrollbar-width: none;
    // overflow-x also makes overflow-y auto, clipping to the padding box: a border outside the box cannot cover
    // the selected underline (margin-bottom:-1px), and the focus ring is clipped too. Leave 4px above and below, draw the border with a background line,
    // and cancel the space with negative margin, so layout and line position are unchanged.
    padding-block: 4px;
    margin-block: 0 -3px;
    border-bottom: none;
    background: linear-gradient(var(--color-border), var(--color-border)) left
      bottom 3px / 100% 1px no-repeat;

    &::-webkit-scrollbar {
      display: none;
    }

    :deep(.ab-segmented-tab) {
      flex-shrink: 0;
      white-space: nowrap;
    }
  }

  // From tablet up, .market__top::after draws the bottom line across the row; only a transparent border placeholder here
  @include forTablet {
    border-bottom-color: transparent;
    background: none;
  }
}

// Phone: title | catalog state / search | status / categories;
// tablet and up: search | status / categories | catalog state, so catalog state width changes no longer push the search box and dropdown
.market__top {
  display: grid;
  grid-template-areas:
    'title meta'
    'search state'
    'tabs tabs';
  grid-template-columns: minmax(0, 1fr) 128px;
  align-items: center;
  gap: 8px;

  @include forTablet {
    grid-template-areas:
      'search search state'
      'tabs meta meta';
    grid-template-columns: minmax(0, 1fr) auto 140px;
    gap: 8px 12px;

    // The category underline spans the whole row (including catalog state), independent of its width;
    // order makes it paint first so the selected underline sits on top
    &:has(.market__tabs)::after {
      content: '';
      grid-column: 1 / -1;
      grid-row: 2;
      align-self: end;
      order: -1;
      border-bottom: 1px solid var(--color-border);
    }
  }
}

// Same height as ab-segmented: 27px label row + bottom line (phone/tablet add the 4px top/bottom space on .market__tabs)
.market__tabs--placeholder {
  box-sizing: content-box;
  height: 27px;

  // On desktop leave a 1px bottom edge like ab-segmented; .market__top::after draws the line
  @include forDesktop {
    border-bottom: 1px solid transparent;
  }

  @include forTouch {
    height: 35px;
  }
}

.market__title,
.market__bar-title {
  margin: 0;
  font-size: 18px;
  font-weight: 650;
}

.market__title {
  grid-area: title;
}

.market__meta {
  display: flex;
  grid-area: meta;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  color: var(--color-text-secondary);
  font-size: 12px;
  white-space: nowrap;
}

.market__verified {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

// No room next to the title on phones: keep only the color block and time, leave the text to screen readers (and the title tooltip)
.market__verified-text {
  @include forMobile {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip: rect(0 0 0 0);
    white-space: nowrap;
  }
}

.market__time {
  font-variant-numeric: tabular-nums;
}

.market__search {
  grid-area: search;
  width: 100%;
  min-width: 0;
}

.market__state {
  grid-area: state;
}

// Reason given by the backend (original English), on its own line
.market__error {
  display: block;
  margin: 4px 0 8px;
  color: var(--color-text-secondary);
  font-family: var(--font-mono);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.market__bar {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}

// Long names take at most two lines; the full name is in the title tooltip
.market__bar-title {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  overflow-wrap: anywhere;
}

// Desktop: list + detail columns scrolling separately; phone: only one of them is shown
.market__panes {
  display: grid;
  grid-template-columns: 1fr;
  grid-template-rows: minmax(0, 1fr);
  flex: 1;
  min-height: 0;

  @include forTablet {
    grid-template-columns: minmax(260px, 320px) 1fr;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    overflow: hidden;
  }
}

.market__list {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: auto;

  @include forTablet {
    border-inline-end: 1px solid var(--color-border);
  }
}

// Triggered only on phones when returning from the detail to the list (see the Transition in the template)
.market-pane-enter-active {
  animation: detail-enter var(--transition-normal) both;
}

// The right column takes at most 45%; the name keeps at least half
.row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) fit-content(45%);
  align-items: baseline;
  gap: 2px 10px;
  flex-shrink: 0;
  min-height: var(--touch-target);
  padding: 10px 12px;
  border-bottom: 1px solid var(--color-border);
  color: var(--color-text);
  text-decoration: none;
  transition: background-color var(--transition-fast);

  &:hover {
    background: var(--color-surface-2);
  }

  &:focus-visible {
    outline: 2px solid var(--color-primary);
    outline-offset: -2px;
  }

  @include forMobile {
    padding: 10px 4px;
  }
}

.row--on {
  background: var(--color-surface-2);
  box-shadow: inset 2px 0 0 var(--color-primary);
}

.row__name {
  min-width: 0;
  overflow: hidden;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.row__version,
.detail__mono {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}

.row__version {
  min-width: 0;
  overflow: hidden;
  color: var(--color-text-secondary);
  font-size: 12px;
  text-align: end;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.row__state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  white-space: nowrap;
}

.row__author {
  min-width: 0;
  overflow: hidden;
  color: var(--color-text-secondary);
  font-size: 12px;
  text-align: end;
  text-overflow: ellipsis;
  white-space: nowrap;
}

// Soft Ink status marker: square color block + ink text
.mark {
  display: inline-block;
  flex: none;
  width: 8px;
  height: 8px;
  border-radius: 2px;
}

.mark--installed {
  background: var(--color-success);
}

.mark--update {
  background: var(--color-warning);
}

.mark--available {
  background: var(--color-text-muted);
}

.market__detail {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
  min-height: 0;
  overflow: auto;
  // Rebuilt by key when switching plugin / entering confirmation: same fade-and-rise as route transitions
  animation: detail-enter var(--transition-normal) both;

  @include forTablet {
    padding: 16px 20px 0;
  }
}

.detail__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.detail__heading {
  min-width: 0;
}

.detail__title {
  margin: 0;
  font-size: 17px;
  font-weight: 650;
  overflow-wrap: anywhere;
}

.detail__desc {
  margin: 2px 0 0;
  color: var(--color-text-secondary);
  font-size: 13px;
  overflow-wrap: anywhere;
}

.detail__kv {
  display: grid;
  grid-template-columns: minmax(64px, max-content) 1fr;
  align-items: baseline;
  gap: 8px 14px;
  margin: 0;
  font-size: 13px;

  dt {
    color: var(--color-text-secondary);

    @include forMobile {
      max-width: 7.5em;
    }
  }

  dd {
    min-width: 0;
    margin: 0;
  }
}

.detail__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.detail__muted {
  color: var(--color-text-secondary);
}

.detail__link {
  color: var(--color-text);
  font-family: var(--font-mono);
  font-size: 12px;
  text-decoration: underline;
  text-decoration-color: var(--color-text-muted);
  text-underline-offset: 3px;
  overflow-wrap: anywhere;

  &:hover {
    text-decoration-color: currentColor;
  }

  &:focus-visible {
    outline: 2px solid var(--color-primary);
    outline-offset: 2px;
  }
}

// Phone: the primary action is pinned to the bottom of the detail scroll area (above the bottom nav)
.detail__sticky {
  position: sticky;
  bottom: 0;
  z-index: var(--z-sticky);
  margin-top: auto;
  padding: 10px 0;
  border-top: 1px solid var(--color-border);
  background: var(--color-bg);
}

.readme {
  padding: 12px 0 16px;
  border-top: 1px solid var(--color-border);
  font-size: 13px;
  line-height: 1.6;
  overflow-wrap: anywhere;

  :deep(h3),
  :deep(h4),
  :deep(h5),
  :deep(h6) {
    margin: 12px 0 4px;
    font-size: 14px;
    font-weight: 650;
  }

  :deep(h3:first-child) {
    margin-top: 0;
  }

  :deep(p),
  :deep(ul),
  :deep(ol) {
    margin: 0 0 8px;
  }

  :deep(ul),
  :deep(ol) {
    padding-inline-start: 20px;
  }

  :deep(ul) {
    list-style: disc;
  }

  :deep(ol) {
    list-style: decimal;
  }

  :deep(code) {
    font-family: var(--font-mono);
    font-size: 12px;
  }

  :deep(pre) {
    margin: 0 0 8px;
    padding: 8px 10px;
    border-radius: var(--radius-sm);
    background: var(--color-surface-2);
    overflow-x: auto;
  }

  :deep(a) {
    color: var(--color-primary);
  }

  :deep(table) {
    display: block;
    overflow-x: auto;
    border-collapse: collapse;
    margin: 0 0 8px;
    font-size: 12px;
    overflow-wrap: normal;
  }

  :deep(th),
  :deep(td) {
    padding: 4px 8px;
    border-bottom: 1px solid var(--color-border);
    text-align: start;
    vertical-align: top;
  }

  :deep(th) {
    font-weight: 600;
  }
}

@keyframes detail-enter {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
}
</style>
