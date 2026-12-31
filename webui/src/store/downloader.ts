import type { QbTorrentInfo, TorrentGroup } from '#/downloader';
import type { PluginInstance } from '#/config';
import type { ApiSuccess } from '#/api';

/** Torrent key for selection: the same hash may exist on several downloader instances */
export function torrentKey(t: QbTorrentInfo): string {
  return `${t.downloader_id}:${t.hash}`;
}

/** At least one downloader instance is configured; plugin downloaders may lack a host field and count as configured */
export function hasConfiguredDownloader(instances: PluginInstance[]): boolean {
  return instances.some((i) => !('host' in i.options) || !!i.options.host);
}

export const useDownloaderStore = defineStore('downloader', () => {
  const torrents = shallowRef<QbTorrentInfo[]>([]);
  // A Set rather than a reactive array: O(1) membership, replaced wholesale to trigger updates
  const selectedKeys = shallowRef(new Set<string>());
  const loading = ref(false);

  const { downloaderData } = useEventStream();
  // SSE frame counter: discard the HTTP result if a new frame arrived during getAll. The server only
  // re-pushes on payload changes, so an old response overwriting a new frame would keep deleted torrents listed.
  let sseFrames = 0;
  // Use pushed data while SSE is connected, saving the downloader.vue page's own 5s polling.
  watch(downloaderData, (data) => {
    if (data === null) return;
    sseFrames += 1;
    torrents.value = data;
  });

  const groups = computed<TorrentGroup[]>(() => {
    const map = new Map<string, QbTorrentInfo[]>();
    for (const t of torrents.value) {
      const key = t.save_path;
      if (!map.has(key)) {
        map.set(key, []);
      }
      map.get(key)!.push(t);
    }

    const result: TorrentGroup[] = [];
    // Regex to detect season-only folder names like "Season 1", "S01", "第1季", etc.
    const seasonOnlyRegex = /^(Season\s*\d+|S\d+|第\d+季)$/i;

    for (const [savePath, items] of map) {
      // Split on backslashes only for Windows paths (drive letter or UNC); POSIX folder names may contain backslashes
      const isWindows = /^([a-z]:|\\\\)/i.test(savePath);
      const parts = savePath.split(isWindows ? /[\\/]/ : '/').filter(Boolean);
      let name = parts[parts.length - 1] || savePath;
      // If the last part is just a season folder, include the parent folder too
      if (parts.length >= 2 && seasonOnlyRegex.test(name)) {
        name = `${parts[parts.length - 2]} / ${name}`;
      }
      const totalSize = items.reduce((sum, t) => sum + t.size, 0);
      const overallProgress =
        totalSize > 0
          ? items.reduce((sum, t) => sum + t.size * t.progress, 0) / totalSize
          : 0;
      result.push({
        name,
        savePath,
        totalSize,
        overallProgress,
        count: items.length,
        torrents: items.sort((a, b) => b.added_on - a.added_on),
      });
    }

    return result.sort((a, b) => a.name.localeCompare(b.name));
  });

  async function getAll() {
    loading.value = true;
    const frames = sseFrames;
    try {
      const data = await apiDownloader.getTorrents();
      if (frames === sseFrames) torrents.value = data;
    } catch {
      // Keep the last known list — a failed 5s poll (e.g. during a backend
      // restart) must not blank the page into a fake "no torrents" state.
    } finally {
      loading.value = false;
    }
  }

  const message = useMessage();
  const { returnUserLangMsg } = useMyI18n();

  // Some instances may have applied despite others failing, so refresh the list either way
  const opts = {
    showMessage: true,
    onSuccess() {
      selectedKeys.value = new Set();
    },
    onFinally: getAll,
  };

  /**
   * Group selected torrents by downloader instance and send one request per instance.
   * Every instance runs; if any request fails or returns status: false, the whole operation counts as failed,
   * so other instances' success does not mask it.
   */
  async function perInstance(
    run: (hashes: string[], downloaderId: string) => Promise<ApiSuccess>
  ) {
    const byInstance = new Map<string, string[]>();
    for (const t of torrents.value) {
      if (!selectedKeys.value.has(torrentKey(t))) continue;
      const hashes = byInstance.get(t.downloader_id) ?? [];
      hashes.push(t.hash);
      byInstance.set(t.downloader_id, hashes);
    }
    const results = await Promise.allSettled(
      [...byInstance].map(([downloaderId, hashes]) => run(hashes, downloaderId))
    );
    let last: ApiSuccess | undefined;
    for (const r of results) {
      // The request error was already reported by the axios interceptor
      if (r.status === 'rejected') throw r.reason;
      if (r.value.status === false) {
        message.error(returnUserLangMsg(r.value));
        throw r.value;
      }
      last = r.value;
    }
    return last;
  }

  const { execute: pauseSelected } = useApi(
    () => perInstance(apiDownloader.pause),
    opts
  );
  const { execute: resumeSelected } = useApi(
    () => perInstance(apiDownloader.resume),
    opts
  );
  const { execute: deleteSelected } = useApi(
    (deleteFiles = false) =>
      perInstance((hashes, downloaderId) =>
        apiDownloader.deleteTorrents(hashes, downloaderId, deleteFiles)
      ),
    opts
  );

  function clearSelection() {
    selectedKeys.value = new Set();
  }

  return {
    torrents,
    groups,
    selectedKeys,
    loading,

    getAll,
    pauseSelected,
    resumeSelected,
    deleteSelected,
    clearSelection,
  };
});
