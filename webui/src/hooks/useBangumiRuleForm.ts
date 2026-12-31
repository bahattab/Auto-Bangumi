import { useClipboard } from '@vueuse/core';
import type { Ref } from 'vue';
import type { BangumiRule } from '#/bangumi';

export interface InfoTag {
  value: string;
  type: 'season' | 'resolution' | 'subtitle' | 'group' | 'etype';
  /** value is an i18n key (translated by the component), not text to show directly */
  i18n?: boolean;
}

/**
 * Form logic shared by ab-add-rss / ab-edit-rule: poster URL, info tags,
 * RSS link copying, and the expanded state of "advanced settings". Each editor keeps its own
 * offset detection/review flow; that is not unified here.
 */
export function useBangumiRuleForm(rule: Ref<BangumiRule>) {
  const posterSrc = computed(() => resolvePosterUrl(rule.value.poster_link));

  const infoTags = computed<InfoTag[]>(() => {
    const tags: InfoTag[] = [];
    const { season, season_raw, dpi, subtitle, group_name, episode_type } =
      rule.value;

    // Regular series get no tag; only the few cases such as movies/specials are marked
    if (episode_type === 'movie' || episode_type === 'special') {
      tags.push({
        value: `homepage.rule.type_${episode_type}`,
        type: 'etype',
        i18n: true,
      });
    }

    if (season || season_raw) {
      const seasonDisplay = season_raw || (season ? `S${season}` : '');
      tags.push({ value: seasonDisplay, type: 'season' });
    }

    if (dpi) {
      tags.push({ value: dpi, type: 'resolution' });
    }

    if (subtitle) {
      tags.push({ value: subtitle, type: 'subtitle' });
    }

    if (group_name) {
      tags.push({ value: group_name, type: 'group' });
    }

    return tags;
  });

  const showAdvanced = ref(true);
  const { copy, copied } = useClipboard({ copiedDuring: 2000, legacy: true });

  async function copyRssLink(link: string) {
    if (!link) return;
    await copy(link);
  }

  return {
    posterSrc,
    infoTags,
    showAdvanced,
    copied,
    copyRssLink,
  };
}
