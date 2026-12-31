/**
 * Passkey type definitions
 */

// Passkey list item
export interface PasskeyItem {
  id: number;
  name: string;
  created_at: string;
  last_used_at: string | null;
  backup_eligible: boolean;
  aaguid: string | null;
}

// Registration options (returned by the backend)
export interface RegistrationOptions {
  challenge: string;
  rp: { name: string; id: string };
  user: {
    id: string;
    name: string;
    displayName: string;
  };
  pubKeyCredParams: Array<{ type: string; alg: number }>;
  timeout?: number;
  excludeCredentials?: Array<{
    type: string;
    id: string;
    transports?: string[];
  }>;
  authenticatorSelection?: {
    residentKey?: string;
    userVerification?: string;
  };
}

// Authentication options
export interface AuthenticationOptions {
  challenge: string;
  timeout?: number;
  rpId?: string;
  allowCredentials?: Array<{
    type: string;
    id: string;
    transports?: string[];
  }>;
  userVerification?: string;
}

// Registration request
export interface PasskeyCreateRequest {
  name: string;
  attestation_response: unknown;
}

// Delete request
export interface PasskeyDeleteRequest {
  passkey_id: number;
}

// Authentication start request
export interface PasskeyAuthStartRequest {
  username?: string; // Optional for discoverable credentials
}

// Authentication finish request
export interface PasskeyAuthFinishRequest {
  username?: string; // Optional for discoverable credentials
  credential: unknown;
}
