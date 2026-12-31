export const apiCheck = {
  /**
   * Check the downloader
   */
  async downloader() {
    const { data } = await axios.get<boolean>('api/v1/check/downloader');
    return data;
  },
};
