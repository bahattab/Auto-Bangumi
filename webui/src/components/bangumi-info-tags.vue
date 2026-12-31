<script lang="ts" setup>
import type { InfoTag } from '@/hooks/useBangumiRuleForm';

defineProps<{
  tags: InfoTag[];
}>();
</script>

<template>
  <div v-if="tags.length > 0" class="info-tags">
    <!-- Movies/specials get an info marker to set them apart from regular metadata;
         the rest are neutral tags -->
    <ab-tag
      v-for="tag in tags"
      :key="tag.type"
      :type="tag.type === 'etype' ? 'info' : 'neutral'"
    >
      {{ tag.i18n ? $t(tag.value) : tag.value }}
    </ab-tag>
  </div>
</template>

<style lang="scss" scoped>
.info-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
</style>
