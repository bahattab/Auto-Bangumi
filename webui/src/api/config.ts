import type { Config, LLMProviderId } from '#/config';
import type { ApiSuccess } from '#/api';

export const apiConfig = {
  /**
   * Get the config data
   */
  async getConfig() {
    const { data } = await axios.get<Config>('api/v1/config/get');
    return data;
  },

  /**
   * Update the config data
   * @param newConfig - the config to save
   */
  async updateConfig(newConfig: Config) {
    const { data } = await axios.patch<ApiSuccess>(
      'api/v1/config/update',
      newConfig
    );
    return data;
  },

  /**
   * Fetch the models available from the selected LLM provider
   * (when api_key is sent masked, the backend falls back to the saved key)
   */
  async getLLMModels(payload: {
    provider: LLMProviderId;
    api_key: string;
    base_url: string;
  }) {
    const { data } = await axios.post<{ models: string[] }>(
      'api/v1/config/llm/models',
      payload,
      { silent: true }
    );
    return data.models;
  },
};
