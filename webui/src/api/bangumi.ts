import type {
  BangumiAPI,
  BangumiRule,
  DetectOffsetRequest,
  DetectOffsetResponse,
  OffsetSuggestion,
} from '#/bangumi';
import type { ApiSuccess } from '#/api';
import type { Torrent } from '#/torrent';

export const apiBangumi = {
  /**
   * Get all bangumi data
   * @returns all bangumi data
   */
  async getAll() {
    const { data } = await axios.get<BangumiAPI[]>('api/v1/bangumi/get/all');
    const result: BangumiRule[] = data.map((bangumi) => ({
      ...bangumi,
      filter: bangumi.filter.split(','),
      rss_link: bangumi.rss_link.split(','),
      air_weekday: bangumi.air_weekday ?? null,
    }));
    return result;
  },

  /**
   * Update the rule for the given bangumiId
   * @param bangumiId - id of the bangumi to update
   * @param bangumiRule
   * @returns data returned by the axios request
   */
  async updateRule(bangumiId: number, bangumiRule: BangumiRule) {
    const rule: BangumiAPI = {
      ...bangumiRule,
      filter: bangumiRule.filter.join(','),
      rss_link: bangumiRule.rss_link.join(','),
    };
    const { id: _id, ...post } = rule;
    const { data } = await axios.patch<ApiSuccess>(
      `api/v1/bangumi/update/${bangumiId}`,
      post
    );
    return data;
  },

  /**
   * Delete the database rule for the given bangumiId; it is rebuilt once matched again
   * @param bangumiId - id of the bangumi to delete
   * @param file - whether to delete the associated files too.
   * @returns data returned by the axios request
   */
  async deleteRule(bangumiId: number | number[], file: boolean) {
    if (typeof bangumiId === 'number') {
      const { data } = await axios.delete<ApiSuccess>(
        `api/v1/bangumi/delete/${bangumiId}`,
        { params: { file } }
      );
      return data;
    }

    const { data } = await axios.post<ApiSuccess>(
      'api/v1/bangumi/delete/many',
      bangumiId,
      { params: { file } }
    );
    return data;
  },

  /**
   * Delete the rule for the given bangumiId. If file is true, also delete the associated files.
   * @param bangumiId - id of the bangumi whose rule is deleted.
   * @param file - whether to delete the associated files too.
   * @returns data returned by the axios request
   */
  async disableRule(bangumiId: number | number[], file: boolean) {
    if (typeof bangumiId === 'number') {
      const { data } = await axios.post<ApiSuccess>(
        `api/v1/bangumi/disable/${bangumiId}`,
        null,
        { params: { file } }
      );
      return data;
    }

    const { data } = await axios.post<ApiSuccess>(
      'api/v1/bangumi/disable/many',
      bangumiId,
      { params: { file } }
    );
    return data;
  },

  /**
   * Enable the rule for the given bangumiId
   * @param bangumiId - id of the bangumi to enable
   */
  async enableRule(bangumiId: number) {
    const { data } = await axios.post<ApiSuccess>(
      `api/v1/bangumi/enable/${bangumiId}`
    );
    return data;
  },

  /**
   * Reset all bangumi data
   */
  async resetAll() {
    const { data } = await axios.post<ApiSuccess>('api/v1/bangumi/reset/all');
    return data;
  },

  /**
   * Refresh the posters of all bangumi that have none
   */
  async refreshPoster() {
    const { data } = await axios.get<ApiSuccess>(
      'api/v1/bangumi/refresh/poster/all'
    );
    return data;
  },

  /**
   * Refresh the airing calendar data from Bangumi.tv
   */
  async refreshCalendar() {
    const { data } = await axios.get<ApiSuccess>(
      'api/v1/bangumi/refresh/calendar'
    );
    return data;
  },

  /**
   * Archive the given bangumi
   * @param bangumiId - id of the bangumi to archive
   */
  async archiveRule(bangumiId: number) {
    const { data } = await axios.patch<ApiSuccess>(
      `api/v1/bangumi/archive/${bangumiId}`
    );
    return data;
  },

  /**
   * Unarchive the given bangumi
   * @param bangumiId - id of the bangumi to unarchive
   */
  async unarchiveRule(bangumiId: number) {
    const { data } = await axios.patch<ApiSuccess>(
      `api/v1/bangumi/unarchive/${bangumiId}`
    );
    return data;
  },

  /**
   * Refresh TMDB metadata and automatically archive finished anime
   */
  async refreshMetadata() {
    const { data } = await axios.get<ApiSuccess>(
      'api/v1/bangumi/refresh/metadata'
    );
    return data;
  },

  /**
   * Get the automatically detected episode offset suggestion
   * @param bangumiId - id of the bangumi
   */
  async suggestOffset(bangumiId: number) {
    const { data } = await axios.get<OffsetSuggestion>(
      `api/v1/bangumi/suggest-offset/${bangumiId}`
    );
    return data;
  },

  /**
   * Detect season/episode mismatches against TMDB
   * @param request - contains the title and the parsed season and episode
   */
  async detectOffset(request: DetectOffsetRequest) {
    const { data } = await axios.post<DetectOffsetResponse>(
      'api/v1/bangumi/detect-offset',
      request
    );
    return data;
  },

  /**
   * Clear the needs-review flag of a bangumi
   * @param bangumiId - id of the bangumi
   */
  async dismissReview(bangumiId: number) {
    const { data } = await axios.post<ApiSuccess>(
      `api/v1/bangumi/dismiss-review/${bangumiId}`
    );
    return data;
  },

  /**
   * Manually set the airing weekday of an anime
   * @param bangumiId - id of the bangumi
   * @param weekday - 0-6 for Mon-Sun, null to reset
   */
  async setWeekday(bangumiId: number, weekday: number | null) {
    const { data } = await axios.patch<ApiSuccess>(
      `api/v1/bangumi/${bangumiId}/weekday`,
      { weekday }
    );
    return data;
  },

  // ── Torrent management ──

  /**
   * Get all torrent records associated with the given anime
   */
  async getTorrents(bangumiId: number) {
    const { data } = await axios.get<Torrent[]>(
      `api/v1/bangumi/${bangumiId}/torrents`
    );
    return data;
  },

  /**
   * Delete all torrent records associated with the given anime
   */
  async deleteAllTorrents(bangumiId: number) {
    const { data } = await axios.delete<ApiSuccess>(
      `api/v1/bangumi/${bangumiId}/torrents`
    );
    return data;
  },

  /**
   * Delete a single torrent record under the given anime
   */
  async deleteTorrent(bangumiId: number, torrentId: number) {
    const { data } = await axios.delete<ApiSuccess>(
      `api/v1/bangumi/${bangumiId}/torrents/${torrentId}`
    );
    return data;
  },

  /**
   * Get all orphan torrents (torrent records not linked to any anime)
   */
  async getOrphanTorrents() {
    const { data } = await axios.get<Torrent[]>(
      'api/v1/bangumi/torrents/orphans'
    );
    return data;
  },

  /**
   * Get the number of orphan torrents
   */
  async getOrphanTorrentCount() {
    const { data } = await axios.get<number>(
      'api/v1/bangumi/torrents/orphans/count'
    );
    return data;
  },

  /**
   * Delete all orphan torrents
   */
  async deleteOrphanTorrents() {
    const { data } = await axios.delete<ApiSuccess>(
      'api/v1/bangumi/torrents/orphans'
    );
    return data;
  },

  /**
   * Delete a single orphan torrent
   */
  async deleteOrphanTorrent(torrentId: number) {
    const { data } = await axios.delete<ApiSuccess>(
      `api/v1/bangumi/torrents/orphans/${torrentId}`
    );
    return data;
  },
};
