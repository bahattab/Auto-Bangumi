<script lang="ts" setup>
import AbTorrentListPage from '@/components/ab-torrent-list-page.vue';
import { apiBangumi } from '@/api/bangumi';

definePage({
  name: 'Bangumi Torrents',
});

const route = useRoute('Bangumi Torrents');
const router = useRouter();
const { t } = useI18n();

// KeepAlive reuses the instance, so route params must stay reactive; invalid ids normalize to null
const bangumiId = computed(() => {
  const id = Number(route.params.id);
  return Number.isInteger(id) && id > 0 ? id : null;
});

// For an invalid id, skip the API and go back to the anime list (only while still on this page,
// so route changes during KeepAlive caching do not trigger a wrong redirect)
watch(
  bangumiId,
  (id) => {
    if (id === null && route.name === 'Bangumi Torrents') {
      router.replace('/bangumi');
    }
  },
  { immediate: true }
);

// The title is the anime name; fall back to #id while the anime list is not loaded (page opened directly).
// Computed separately so that loading the list only updates the title without rebuilding callbacks such as loadFn
const { bangumi } = storeToRefs(useBangumiStore());
const title = computed(() => {
  const id = bangumiId.value;
  const name = bangumi.value.find((b) => b.id === id)?.official_title;
  return name
    ? `${name} · ${t('homepage.torrents.title')}`
    : `${t('homepage.torrents.title')} #${id}`;
});

// Build props once the id is narrowed; changing the param remounts and reloads via :key
const pageProps = computed(() => {
  const id = bangumiId.value;
  if (id === null) return null;
  return {
    loadFn: () => apiBangumi.getTorrents(id),
    deleteOne: (torrentId: number) => apiBangumi.deleteTorrent(id, torrentId),
    deleteAll: () => apiBangumi.deleteAllTorrents(id),
  };
});
</script>

<template>
  <AbTorrentListPage
    v-if="pageProps"
    :key="bangumiId ?? -1"
    v-bind="pageProps"
    :title="title"
  />
</template>
