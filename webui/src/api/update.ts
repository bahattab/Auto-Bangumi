import type { UpdateApplyResult, UpdateInfo } from '#/update';

export const apiUpdate = {
  /**
   * Check for updates: query GitHub Releases; returns the latest version, update notes and local overlay state.
   * @param channel - update channel (stable/beta); omit to use the backend's configured default
   */
  async check(channel?: string, force = false) {
    const { data } = await axios.get<UpdateInfo>('api/v1/update/check', {
      params: { ...(channel ? { channel } : {}), ...(force ? { force } : {}) },
    });
    return data;
  },

  /**
   * Apply an update: download bundle → verify → write the overlay; on success the backend restarts to apply it.
   * @param channel - update channel (stable/beta)
   */
  async apply(channel?: string) {
    const { data } = await axios.post<UpdateApplyResult>(
      'api/v1/update/apply',
      null,
      { params: channel ? { channel } : undefined }
    );
    return data;
  },

  /**
   * Roll back: restore the previous overlay version (image version if no backup); applied after restart.
   */
  async rollback() {
    const { data } = await axios.post<UpdateApplyResult>(
      'api/v1/update/rollback'
    );
    return data;
  },
};
