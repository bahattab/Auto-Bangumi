import type { Ref } from 'vue';
import type { DownloaderInstances } from '#/downloader';
import { apiDownloader } from '@/api/downloader';

/**
 * Downloader instance list: downloader choice for rules / subscriptions and instance labels in the torrent list.
 * With ``open``, fetch each time it opens (becomes true); otherwise fetch once on component creation,
 * so adding/removing instances in settings needs no page reload; on failure keep an empty list, i.e. single instance.
 */
export function useDownloaderInstances(open?: Ref<boolean>) {
  const data = ref<DownloaderInstances>({ default: '', instances: [] });
  function load() {
    apiDownloader.instances().then(
      (value) => {
        data.value = value;
      },
      () => {}
    );
  }
  if (open) {
    watch(open, (value) => value && load(), { immediate: true });
  } else {
    load();
  }
  const multiple = computed(() => data.value.instances.length > 1);
  const options = computed(() =>
    data.value.instances.map((i) => ({
      label: `${i.id} · ${i.provider}`,
      value: i.id,
    }))
  );
  return { data, multiple, options };
}
