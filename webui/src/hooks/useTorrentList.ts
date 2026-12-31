import type { Torrent } from '#/torrent';

export function useTorrentList(loadFn: () => Promise<Torrent[]>) {
  const { t } = useI18n();
  const message = useMessage();
  const torrents = ref<Torrent[]>([]);
  const selectedIds = ref<Set<number>>(new Set());

  async function load() {
    try {
      torrents.value = await loadFn();
    } catch {
      torrents.value = [];
      message.error(t('homepage.torrents.load_failed'));
    }
    selectedIds.value = new Set();
  }

  const allSelected = computed(
    () =>
      torrents.value.length > 0 &&
      selectedIds.value.size === torrents.value.length
  );

  function toggleAll() {
    selectedIds.value = allSelected.value
      ? new Set()
      : new Set(torrents.value.map((t) => t.id));
  }

  function toggleOne(id: number) {
    const next = new Set(selectedIds.value);
    if (next.has(id)) {
      next.delete(id);
    } else {
      next.add(id);
    }
    selectedIds.value = next;
  }

  async function runDelete(fn: () => Promise<unknown>, label: string) {
    try {
      await fn();
      message.success(label);
    } catch {
      message.error(t('homepage.torrents.delete_failed'));
    } finally {
      // Refresh on partial failure (Promise.all fan-out) too, so deleted rows do not linger
      await load();
    }
  }

  return {
    torrents,
    selectedIds,
    load,
    allSelected,
    toggleAll,
    toggleOne,
    runDelete,
  };
}
