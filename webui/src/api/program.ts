import type { ApiSuccess } from '#/api';

export const apiProgram = {
  /**
   * Restart
   */
  async restart() {
    const { data } = await axios.post<ApiSuccess>('api/v1/restart');
    return data;
  },

  /**
   * Start
   */
  async start() {
    const { data } = await axios.post<ApiSuccess>('api/v1/start');
    return data;
  },

  /**
   * Stop
   */
  async stop() {
    const { data } = await axios.post<ApiSuccess>('api/v1/stop');
    return data;
  },

  /**
   * Status
   */
  async status() {
    const { data } = await axios.get<{ status: boolean; version: string }>(
      'api/v1/status',
      { silent: true }
    );

    return data!;
  },

  /**
   * Shut down
   */
  async shutdown() {
    const { data } = await axios.post<ApiSuccess>('api/v1/shutdown');
    return data;
  },
};
