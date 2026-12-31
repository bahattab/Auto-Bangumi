<script lang="ts" setup>
import type { VNodeChild } from 'vue';
import {
  type DataTableColumns,
  type DataTableRowKey,
  NDataTable,
} from 'naive-ui';
import AbProgress from '@/components/basic/ab-progress.vue';
import AbTag from '@/components/basic/ab-tag.vue';
import { useElementSize, useMediaQuery } from '@vueuse/core';
import { useConfirm } from '@/hooks/useConfirm';
import type { QbTorrentInfo, TorrentGroup } from '#/downloader';
import { useDownloaderInstances } from '@/hooks/useDownloaderInstances';
import { hasConfiguredDownloader, torrentKey } from '@/store/downloader';

const { tr } = useTranslator();
definePage({
  name: 'Downloader',
});

const { t } = useMyI18n();
const { config } = storeToRefs(useConfigStore());
const { getConfig } = useConfigStore();
const { groups, selectedKeys, loading } = storeToRefs(useDownloaderStore());
const {
  getAll,
  pauseSelected,
  resumeSelected,
  deleteSelected,
  clearSelection,
} = useDownloaderStore();
const { confirm } = useConfirm();

async function onDeleteSelected() {
  const ok = await confirm({
    title: t('downloader.action.delete'),
    body: t('downloader.action.delete_confirm'),
    confirmText: t('downloader.action.delete'),
    danger: true,
  });
  if (ok) deleteSelected(false);
}

const isNull = computed(
  () => !hasConfiguredDownloader(config.value.plugins.instances)
);

const { connected: sseConnected } = useEventStream();

const isActive = ref(false);
const { pause, resume } = useIntervalFn(
  () => {
    // Skip this poll when SSE has taken over torrent list pushes or the page is hidden.
    if (sseConnected.value || document.hidden) return;
    getAll();
  },
  5000,
  { immediate: false }
);

onActivated(async () => {
  isActive.value = true;
  await getConfig();
  if (isActive.value && !isNull.value) {
    getAll();
    resume();
  }
});

onDeactivated(() => {
  isActive.value = false;
  pause();
  clearSelection();
});

function formatSize(bytes: number): string {
  if (bytes === 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  return `${(bytes / 1024 ** i).toFixed(1)} ${units[i]}`;
}

function formatSpeed(bytesPerSec: number): string {
  if (bytesPerSec === 0) return '-';
  return `${formatSize(bytesPerSec)}/s`;
}

function formatEta(seconds: number): string {
  if (seconds <= 0 || seconds === 8640000) return '-';
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m`;
  // Must not be named h: unimport goes by name, and a `const h` in the module stops the auto-import of vue's h()
  const hours = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  return `${hours}h${m}m`;
}

function stateLabel(state: string): string {
  const map: Record<string, string> = {
    downloading: t('downloader.state.downloading'),
    uploading: t('downloader.state.seeding'),
    pausedDL: t('downloader.state.paused'),
    pausedUP: t('downloader.state.paused'),
    // qBittorrent 5.0+ renamed the paused* states to stopped*
    stoppedDL: t('downloader.state.paused'),
    stoppedUP: t('downloader.state.paused'),
    stalledDL: t('downloader.state.stalled'),
    stalledUP: t('downloader.state.seeding'),
    queuedDL: t('downloader.state.queued'),
    queuedUP: t('downloader.state.queued'),
    checkingDL: t('downloader.state.checking'),
    checkingUP: t('downloader.state.checking'),
    error: t('downloader.state.error'),
    missingFiles: t('downloader.state.error'),
    metaDL: t('downloader.state.metadata'),
  };
  return map[state] || state;
}

function stateType(state: string): 'neutral' | 'success' | 'info' | 'danger' {
  if (state.includes('paused') || state.includes('stopped')) return 'neutral';
  if (state === 'downloading' || state === 'forcedDL') return 'success';
  if (state.includes('UP') || state === 'uploading') return 'info';
  if (state === 'error' || state === 'missingFiles') return 'danger';
  return 'info';
}

/** Group header row: shown as a tree parent in the same virtual table; children are the group's torrents */
interface GroupRow {
  key: string;
  group: TorrentGroup;
  children: QbTorrentInfo[];
}
type Row = QbTorrentInfo | GroupRow;

function isGroupRow(row: Row): row is GroupRow {
  return 'group' in row;
}

function rowKey(row: Row): string {
  return isGroupRow(row) ? row.key : torrentKey(row);
}

function rowClassName(row: Row): string {
  return isGroupRow(row) ? 'group-row' : '';
}

/** The group header's name cell spans the other columns; torrent column renderers handle torrent rows only */
function torrentCell(render: (row: QbTorrentInfo) => VNodeChild) {
  return (row: Row) => (isGroupRow(row) ? null : render(row));
}

const rows = computed<GroupRow[]>(() =>
  groups.value.map((group) => ({
    key: `group:${group.savePath}`,
    group,
    children: group.torrents,
  }))
);

// Track collapsed groups; newly appearing groups are expanded by default
const collapsed = shallowRef(new Set<string>());
const expandedKeys = computed(() =>
  rows.value.filter((r) => !collapsed.value.has(r.key)).map((r) => r.key)
);

function onExpandedChange(keys: DataTableRowKey[]) {
  const open = new Set(keys);
  collapsed.value = new Set(
    rows.value.map((r) => r.key).filter((k) => !open.has(k))
  );
}

const checkedKeys = computed(() => [...selectedKeys.value]);

// Cascading selection includes group header keys; keep torrent keys only
function onCheckedChange(keys: DataTableRowKey[]) {
  const groupKeys = new Set(rows.value.map((r) => r.key));
  selectedKeys.value = new Set(
    keys.filter((k) => !groupKeys.has(k as string)) as string[]
  );
}

// With several downloader instances, show which instance each torrent is on
const downloaders = useDownloaderInstances();

const { isMobile, isTablet } = useBreakpointQuery();
// Narrow tablet (640–767px) has no room for the download speed column
const isNarrowTablet = useMediaQuery('(max-width: 767px)');

function progressCell(row: QbTorrentInfo) {
  return h(AbProgress, {
    value: row.progress * 100,
    label: `${Math.round(row.progress * 100)}%`,
    state:
      row.state === 'error' || row.state === 'missingFiles'
        ? 'error'
        : 'active',
  });
}

function stateCell(row: QbTorrentInfo) {
  return h(AbTag, { type: stateType(row.state), title: stateLabel(row.state) });
}

// Data columns: tabular numbers right-aligned so decimal points and units line up
const numCol = { align: 'right', className: 'num-col' } as const;

// Phones keep only checkbox and name columns; progress/status/size move to a line under the name
function mobileNameCell(row: QbTorrentInfo) {
  return h('div', { class: 'torrent-cell' }, [
    h('div', { class: 'torrent-name' }, tr(row.name, true)),
    h('div', { class: 'torrent-meta' }, [
      progressCell(row),
      stateCell(row),
      h('span', { class: 'num-col' }, formatSize(row.size)),
      downloaders.multiple.value
        ? h('span', { class: 'num-col torrent-instance' }, row.downloader_id)
        : null,
    ]),
  ]);
}

// Fixed column widths + minimum name column width
function columnsWidth(cols: DataTableColumns<Row>) {
  return cols.reduce((sum, col) => {
    if (col.type === 'selection') return sum + 40;
    const c = col as { width?: number; minWidth?: number };
    return sum + (c.width ?? c.minWidth ?? 0);
  }, 0);
}

// Narrow desktop (1024–1279px, or sidebar expanded) cannot fit all columns: by available width drop, in order,
// seeds/peers, ETA and upload speed, with no unhinted horizontal scroll
const contentRef = ref<HTMLElement | null>(null);
const { width: contentWidth } = useElementSize(contentRef);

const tableColumnsValue = computed<DataTableColumns<Row>>(() => {
  const nameCol: DataTableColumns<Row>[number] = {
    title: t('downloader.torrent.name'),
    key: 'name',
    // CSS ellipsis + title: a tooltip with no per-row width measurement
    ellipsis: !isMobile.value,
    className: 'name-col',
    // Tablet: tighten name and progress columns; total width stays within the content area (672px at 768px)
    minWidth: isTablet.value ? 150 : 200,
    colSpan: (row: Row): number =>
      isGroupRow(row) ? tableColumnsValue.value.length - 1 : 1,
    cellProps: (row) => ({
      title: isGroupRow(row) ? row.group.savePath : row.name,
    }),
    render: (row) => {
      if (!isGroupRow(row))
        return isMobile.value ? mobileNameCell(row) : tr(row.name, true);
      const label = `${tr(row.group.name)} (${row.group.count})`;
      // Column ellipsis is off on phones; the group name truncates itself
      return isMobile.value
        ? h(
            'span',
            { class: 'torrent-cell' },
            h('span', { class: 'torrent-name' }, label)
          )
        : label;
    },
  };
  if (isMobile.value) return [{ type: 'selection' }, nameCol];

  let cols: DataTableColumns<Row> = [
    { type: 'selection' },
    nameCol,
    {
      title: t('downloader.torrent.progress'),
      key: 'progress',
      width: isTablet.value ? 120 : 140,
      render: torrentCell(progressCell),
    },
    {
      title: t('downloader.torrent.status'),
      key: 'state',
      width: 130,
      render: torrentCell(stateCell),
    },
    {
      title: t('downloader.torrent.size'),
      key: 'size',
      width: 100,
      ...numCol,
      render: torrentCell((row) => formatSize(row.size)),
    },
    ...(isNarrowTablet.value
      ? []
      : [
          {
            title: t('downloader.torrent.dlspeed'),
            key: 'dlspeed',
            width: 110,
            ...numCol,
            render: torrentCell((row) => formatSpeed(row.dlspeed)),
          },
        ]),
    // Not enough width on tablet: drop upload speed, ETA, seeds/peers
    ...(isTablet.value
      ? []
      : [
          {
            title: t('downloader.torrent.upspeed'),
            key: 'upspeed',
            width: 110,
            ...numCol,
            render: torrentCell((row) => formatSpeed(row.upspeed)),
          },
          {
            title: 'ETA',
            key: 'eta',
            width: 72,
            ...numCol,
            render: torrentCell((row) => formatEta(row.eta)),
          },
          {
            title: t('downloader.torrent.peers'),
            key: 'peers',
            width: 110,
            ...numCol,
            render: torrentCell(
              (row) => `${row.num_seeds} / ${row.num_leechs}`
            ),
          },
        ]),
    // With several downloader instances it goes last; fixed width, the name column is the only flexible one
    ...(downloaders.multiple.value
      ? [
          {
            title: t('downloader.torrent.instance'),
            key: 'downloader_id',
            width: 130,
            ellipsis: true,
            cellProps: (row: Row) => ({
              title: isGroupRow(row) ? undefined : row.downloader_id,
            }),
          },
        ]
      : []),
  ];
  for (const key of ['peers', 'eta', 'upspeed']) {
    if (!contentWidth.value || columnsWidth(cols) <= contentWidth.value) break;
    cols = cols.filter((col) => (col as { key?: string }).key !== key);
  }
  return cols;
});

// Table minimum width: WebKit ignores <col> min-width under table-layout: fixed,
// and without scroll-x the name column is computed as 0
const tableMinWidth = computed(() => columnsWidth(tableColumnsValue.value));
</script>

<template>
  <div class="page-downloader">
    <div v-if="isNull" class="page-empty">
      <ab-empty
        :title="$t('downloader.empty.title')"
        :description="$t('downloader.empty.subtitle')"
      >
        <template #action>
          <ol class="empty-steps" role="list">
            <li v-for="n in 3" :key="n">
              <span class="empty-steps-title">{{
                $t(`downloader.empty.step${n}_title`)
              }}</span>
              {{ $t(`downloader.empty.step${n}_desc`) }}
            </li>
          </ol>
          <ab-button variant="primary" @click="$router.push('/config')">
            {{ $t('sidebar.config') }}
          </ab-button>
        </template>
      </ab-empty>
    </div>

    <div v-else ref="contentRef" class="downloader-content">
      <div v-if="groups.length === 0 && !loading" class="downloader-empty">
        {{ $t('downloader.empty_torrents') }}
      </div>

      <!-- A single virtual-scroll table renders only visible rows; kept out of NCollapseItem so SSE data can refresh rows -->
      <!-- Render after measuring content width: columns depend on width, so the first frame does not show all then collapse -->
      <NDataTable
        v-else-if="contentWidth"
        class="downloader-table"
        :columns="tableColumnsValue"
        :data="rows"
        :row-key="rowKey"
        :row-class-name="rowClassName"
        :pagination="false"
        :bordered="false"
        :checked-row-keys="checkedKeys"
        :expanded-row-keys="expandedKeys"
        :scroll-x="tableMinWidth"
        virtual-scroll
        flex-height
        size="small"
        @update:checked-row-keys="onCheckedChange"
        @update:expanded-row-keys="onExpandedChange"
      />

      <!-- The action bar occupies space at the bottom of the content column (not fixed): covers neither table nor bottom bar, no reserved padding needed;
           the outer grid row height transitions 0fr↔1fr and the table height changes smoothly with it -->
      <Transition name="action-bar">
        <div v-if="selectedKeys.size > 0" class="action-bar-wrap">
          <div class="action-bar-clip">
            <div class="action-bar">
              <span class="action-bar-count">
                {{ selectedKeys.size }} {{ $t('downloader.selected') }}
              </span>
              <div class="action-bar-buttons">
                <ab-button variant="primary" size="sm" @click="resumeSelected">
                  {{ $t('downloader.action.resume') }}
                </ab-button>
                <ab-button variant="secondary" size="sm" @click="pauseSelected">
                  {{ $t('downloader.action.pause') }}
                </ab-button>
                <ab-button variant="danger" size="sm" @click="onDeleteSelected">
                  {{ $t('downloader.action.delete') }}
                </ab-button>
              </div>
            </div>
          </div>
        </div>
      </Transition>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.page-downloader {
  overflow: auto;
  flex-grow: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.downloader-content {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
}

// flex-height: the table fills the remaining page height and virtual scrolling happens in the table body
.downloader-table {
  flex: 1;
  min-height: 0;

  :deep(.group-row .n-data-table-td) {
    font-weight: 600;
  }

  // Tree indent and expand button take 40px; the name must not wrap to the next line
  :deep(.name-col) {
    white-space: nowrap;
  }

  :deep(.name-col .n-data-table-td__ellipsis) {
    max-width: calc(100% - 40px);
  }

  :deep(.num-col) {
    white-space: nowrap;
  }

  // The column className also applies to th: monospace only on cells, so headers match other columns
  :deep(td.num-col),
  :deep(.torrent-meta .num-col) {
    font-family: var(--font-mono);
    font-size: 13px;
    font-variant-numeric: tabular-nums;
  }

  // Phone name cell: name on one ellipsized line, progress/status/size on the line below
  :deep(.torrent-cell) {
    display: inline-flex;
    flex-direction: column;
    gap: 4px;
    width: calc(100% - 40px);
    vertical-align: top;
  }

  :deep(.torrent-name) {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  // Fixed-width progress bar: equal track length and aligned status labels across rows; size right-aligned, wraps when the cell is too narrow
  :deep(.torrent-meta) {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 8px;
    font-size: 12px;
    color: var(--color-text-secondary);

    .ab-progress {
      flex: 0 0 80px;
    }

    > .num-col {
      margin-inline-start: auto;
    }

    // With several instances the instance id takes its own line, ellipsized if long
    > .torrent-instance {
      flex-basis: 100%;
      min-width: 0;
      margin-inline-start: 0;
      overflow: hidden;
      text-overflow: ellipsis;
    }
  }
}

.downloader-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 1;
  color: var(--color-text-secondary);
  font-size: 14px;
}

.action-bar-wrap {
  flex-shrink: 0;
  display: grid;
  grid-template-rows: 1fr;
}

.action-bar-clip {
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.action-bar {
  align-self: center;
  // Spacing from the table is a margin inside the collapsible cell, so it transitions when shown/hidden
  margin-top: 12px;
  display: flex;
  align-items: center;
  gap: 16px;
  max-width: 100%;
  padding: 10px 20px;
  border-radius: var(--radius-md);
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  box-shadow: var(--shadow-md);

  @media (width < 640px) {
    align-self: stretch;
    flex-direction: column;
    gap: 8px;
    padding: 12px 16px;
  }
}

.action-bar-count {
  font-size: 13px;
  color: var(--color-text-secondary);
  white-space: nowrap;
}

.action-bar-buttons {
  display: flex;
  gap: 8px;

  @media (width < 640px) {
    width: 100%;

    :deep(.ab-btn) {
      flex: 1;
    }
  }
}

.action-bar-enter-active,
.action-bar-leave-active {
  transition:
    grid-template-rows var(--transition-normal),
    opacity var(--transition-normal);

  // Clip only during the transition; at rest do not clip the action bar shadow
  .action-bar-clip {
    overflow: hidden;
  }
}

.action-bar-enter-from,
.action-bar-leave-to {
  grid-template-rows: 0fr;
  opacity: 0;
}
</style>
