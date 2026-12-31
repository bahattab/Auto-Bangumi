import type { BangumiRule } from '#/bangumi';

/** Anime group keyed by official_title + season, shared by the calendar
    page/board/cards */
export interface BangumiGroup {
  key: string;
  primary: BangumiRule;
  rules: BangumiRule[];
}
