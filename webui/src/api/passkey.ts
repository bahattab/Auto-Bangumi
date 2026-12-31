import type { ApiSuccess } from '#/api';
import type { SessionSuccess } from '#/auth';
import type {
  AuthenticationOptions,
  PasskeyAuthFinishRequest,
  PasskeyAuthStartRequest,
  PasskeyCreateRequest,
  PasskeyDeleteRequest,
  PasskeyItem,
  RegistrationOptions,
} from '#/passkey';

/**
 * Passkey API client
 */
export const apiPasskey = {
  // ============ Registration flow ============

  /**
   * Get registration options (step 1)
   */
  async getRegistrationOptions(): Promise<RegistrationOptions> {
    const { data } = await axios.post<RegistrationOptions>(
      'api/v1/passkey/register/options'
    );
    return data;
  },

  /**
   * Submit the registration result (step 2)
   */
  async verifyRegistration(request: PasskeyCreateRequest): Promise<ApiSuccess> {
    const { data } = await axios.post<ApiSuccess>(
      'api/v1/passkey/register/verify',
      request
    );
    return data;
  },

  // ============ Authentication flow ============

  /**
   * Get login options (step 1)
   */
  async getLoginOptions(
    request: PasskeyAuthStartRequest
  ): Promise<AuthenticationOptions> {
    const { data } = await axios.post<AuthenticationOptions>(
      'api/v1/passkey/auth/options',
      request
    );
    return data;
  },

  /**
   * Submit the authentication result (step 2)
   */
  async loginWithPasskey(
    request: PasskeyAuthFinishRequest
  ): Promise<SessionSuccess> {
    const { data } = await axios.post<SessionSuccess>(
      'api/v1/passkey/auth/verify',
      request
    );
    return data;
  },

  // ============ Management ============

  /**
   * Get the Passkey list
   */
  async list(): Promise<PasskeyItem[]> {
    const { data } = await axios.get<PasskeyItem[]>('api/v1/passkey/list', {
      silent: true,
    });
    return data;
  },

  /**
   * Delete a Passkey
   */
  async delete(request: PasskeyDeleteRequest): Promise<ApiSuccess> {
    const { data } = await axios.post<ApiSuccess>(
      'api/v1/passkey/delete',
      request
    );
    return data;
  },
};
