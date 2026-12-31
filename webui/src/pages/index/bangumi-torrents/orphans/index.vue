<script lang="ts" setup>
import AbTorrentListPage from '@/components/ab-torrent-list-page.vue';
import { apiBangumi } from '@/api/bangumi';

definePage({
  name: 'Orphan Torrents',
});

const { t } = useI18n();
const title = computed(() => t('homepage.others.title'));
// Closures live in the script: vue-tsc 3.3 mistakes imported objects in template closures for refs and adds .value
const loadFn = () => apiBangumi.getOrphanTorrents();
const deleteOne = (id: number) => apiBangumi.deleteOrphanTorrent(id);
const deleteAll = () => apiBangumi.deleteOrphanTorrents();
</script>

<template>
  <AbTorrentListPage
    :title="title"
    :load-fn="loadFn"
    :delete-one="deleteOne"
    :delete-all="deleteAll"
  />
</template>
