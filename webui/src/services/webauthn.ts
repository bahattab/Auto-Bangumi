import { apiPasskey } from '@/api/passkey';

/**
 * WebAuthn browser API wrapper
 * Handles Base64URL encoding and browser compatibility
 */

// ============ Utilities ============

function base64UrlToBuffer(base64url: string): ArrayBuffer {
  // Add missing padding
  const base64 = base64url.replace(/-/g, '+').replace(/_/g, '/');
  const padding = '='.repeat((4 - (base64.length % 4)) % 4);
  const binary = atob(base64 + padding);

  const buffer = new ArrayBuffer(binary.length);
  const bytes = new Uint8Array(buffer);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return buffer;
}

function bufferToBase64Url(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = '';
  for (let i = 0; i < bytes.length; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=/g, '');
}

// ============ Registration flow ============

/**
 * Register a new Passkey
 * @param deviceName device name (user input)
 */
export async function registerPasskey(deviceName: string): Promise<void> {
  // 1. Get registration options
  const options = await apiPasskey.getRegistrationOptions();

  // 2. Convert the options to browser API format
  const createOptions: PublicKeyCredentialCreationOptions = {
    challenge: base64UrlToBuffer(options.challenge),
    rp: options.rp,
    user: {
      id: base64UrlToBuffer(options.user.id),
      name: options.user.name,
      displayName: options.user.displayName,
    },
    pubKeyCredParams: options.pubKeyCredParams.map((p) => ({
      type: p.type as PublicKeyCredentialType,
      alg: p.alg,
    })),
    timeout: options.timeout || 60000,
    excludeCredentials: options.excludeCredentials?.map((cred) => ({
      type: cred.type as PublicKeyCredentialType,
      id: base64UrlToBuffer(cred.id),
      transports: cred.transports as AuthenticatorTransport[],
    })),
    authenticatorSelection:
      options.authenticatorSelection as AuthenticatorSelectionCriteria,
  };

  // 3. Call the browser WebAuthn API
  let credential: PublicKeyCredential;
  try {
    const result = await navigator.credentials.create({
      publicKey: createOptions,
    });
    if (!result) {
      throw new Error('No credential returned');
    }
    credential = result as PublicKeyCredential;
  } catch (e: unknown) {
    if (e instanceof DOMException) {
      if (e.name === 'NotAllowedError') {
        throw new Error('Authentication was cancelled or timed out');
      }
      if (e.name === 'SecurityError') {
        throw new Error(
          'WebAuthn requires a secure context (HTTPS or localhost)'
        );
      }
      throw new Error(`Browser rejected the request: ${e.message}`);
    }
    throw e;
  }

  // 4. Serialize the credential to JSON
  const response = credential.response as AuthenticatorAttestationResponse;
  const attestationResponse = {
    id: credential.id,
    rawId: bufferToBase64Url(credential.rawId),
    type: credential.type,
    response: {
      clientDataJSON: bufferToBase64Url(response.clientDataJSON),
      attestationObject: bufferToBase64Url(response.attestationObject),
    },
  };

  // 5. Submit to the backend for verification
  await apiPasskey.verifyRegistration({
    name: deviceName,
    attestation_response: attestationResponse,
  });
}

// ============ Authentication flow ============

/**
 * Log in with a Passkey
 * @param username username (optional; discoverable credential mode when omitted)
 */
export async function loginWithPasskey(username?: string): Promise<void> {
  // 1. Get authentication options
  const options = await apiPasskey.getLoginOptions(
    username ? { username } : {}
  );

  // 2. Convert the options
  const getOptions: PublicKeyCredentialRequestOptions = {
    challenge: base64UrlToBuffer(options.challenge),
    timeout: options.timeout || 60000,
    rpId: options.rpId,
    // allowCredentials is undefined for discoverable credentials mode
    allowCredentials: options.allowCredentials?.map((cred) => ({
      type: cred.type as PublicKeyCredentialType,
      id: base64UrlToBuffer(cred.id),
      transports: cred.transports as AuthenticatorTransport[],
    })),
    userVerification: options.userVerification as UserVerificationRequirement,
  };

  // 3. Call the browser API
  const credential = (await navigator.credentials.get({
    publicKey: getOptions,
  })) as PublicKeyCredential;

  if (!credential) {
    throw new Error('Failed to get credential');
  }

  // 4. Serialize the response
  const response = credential.response as AuthenticatorAssertionResponse;
  const assertionResponse = {
    id: credential.id,
    rawId: bufferToBase64Url(credential.rawId),
    type: credential.type,
    response: {
      clientDataJSON: bufferToBase64Url(response.clientDataJSON),
      authenticatorData: bufferToBase64Url(response.authenticatorData),
      signature: bufferToBase64Url(response.signature),
      userHandle: response.userHandle
        ? bufferToBase64Url(response.userHandle)
        : null,
    },
  };

  // 5. Submit to the backend to verify and log in
  await apiPasskey.loginWithPasskey({
    ...(username && { username }),
    credential: assertionResponse,
  });
}

// ============ Browser support detection ============

export function isWebAuthnSupported(): boolean {
  return !!(
    window.PublicKeyCredential &&
    navigator.credentials &&
    navigator.credentials.create
  );
}

export async function isPlatformAuthenticatorAvailable(): Promise<boolean> {
  if (!isWebAuthnSupported()) return false;

  try {
    return await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable();
  } catch {
    return false;
  }
}
