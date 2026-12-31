"""
WebAuthn authentication service layer
Wraps the complexity of py_webauthn, providing clear registration and authentication
interfaces
"""

import base64
import json
import logging
import time
from collections import OrderedDict

from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import (
    parse_authentication_credential_json,
    parse_client_data_json,
)
from webauthn.helpers.cose import COSEAlgorithmIdentifier
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    CredentialDeviceType,
    PublicKeyCredentialDescriptor,
    PublicKeyCredentialType,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from module.models.passkey import Passkey

logger = logging.getLogger(__name__)


class WebAuthnService:
    """WebAuthn core business logic"""

    def __init__(self, rp_id: str, rp_name: str, origin: str):
        """
        Args:
            rp_id: Relying party ID (e.g., "localhost" or "autobangumi.example.com")
            rp_name: Relying party name (e.g., "AutoBangumi")
            origin: Frontend origin (e.g., "http://localhost:5173")
        """
        self.rp_id = rp_id
        self.rp_name = rp_name
        self.origin = origin

        self._CHALLENGE_TTL = 300
        self._CHALLENGE_MAX = 100
        # Keyed by base64url-encoded challenge value -> (challenge_bytes, created_at, logical_key)
        self._challenges: dict[str, tuple[bytes, float, str]] = {}

    def _cleanup_expired(self) -> None:
        now = time.time()
        expired = [
            k
            for k, (_, ts, _) in self._challenges.items()
            if now - ts > self._CHALLENGE_TTL
        ]
        for k in expired:
            del self._challenges[k]

    def _store_challenge(self, logical_key: str, challenge: bytes) -> None:
        self._cleanup_expired()
        if len(self._challenges) >= self._CHALLENGE_MAX:
            oldest = min(self._challenges, key=lambda k: self._challenges[k][1])
            del self._challenges[oldest]
        b64key = self.base64url_encode(challenge)
        self._challenges[b64key] = (challenge, time.time(), logical_key)

    def _pop_challenge_by_key(self, logical_key: str) -> bytes | None:
        self._cleanup_expired()
        for b64key, (challenge, _, lk) in list(self._challenges.items()):
            if lk == logical_key:
                del self._challenges[b64key]
                return challenge
        return None

    def _pop_challenge_by_value(self, challenge: bytes) -> bytes | None:
        self._cleanup_expired()
        b64key = self.base64url_encode(challenge)
        entry = self._challenges.pop(b64key, None)
        if entry:
            return entry[0]
        return None

    # ============ Registration flow ============

    def generate_registration_options(
        self, username: str, user_id: int, existing_passkeys: list[Passkey]
    ) -> dict:
        """
        Generate WebAuthn registration options

        Args:
            username: Username
            user_id: User ID (converted to bytes)
            existing_passkeys: The user's existing Passkeys (to exclude)

        Returns:
            JSON-serializable registration options
        """
        # Turn existing credentials into an exclude list
        exclude_credentials = [
            PublicKeyCredentialDescriptor(
                id=self.base64url_decode(pk.credential_id),
                type=PublicKeyCredentialType.PUBLIC_KEY,
                transports=self._parse_transports(pk.transports),
            )
            for pk in existing_passkeys
        ]

        options = generate_registration_options(
            rp_id=self.rp_id,
            rp_name=self.rp_name,
            user_id=str(user_id).encode("utf-8"),
            user_name=username,
            user_display_name=username,
            exclude_credentials=exclude_credentials if exclude_credentials else None,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED,  # Required for usernameless login
                user_verification=UserVerificationRequirement.PREFERRED,
            ),
            supported_pub_key_algs=[
                COSEAlgorithmIdentifier.ECDSA_SHA_256,  # -7: ES256
                COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_256,  # -257: RS256
            ],
        )

        self._store_challenge(f"reg_{username}", options.challenge)
        logger.debug("Generated registration challenge for %s", username)

        return json.loads(options_to_json(options))

    def verify_registration(
        self, username: str, credential: dict, device_name: str
    ) -> Passkey:
        """
        Verify the registration response and create a Passkey object

        Args:
            username: Username
            credential: Credential response from the frontend
            device_name: Device name entered by the user

        Returns:
            Passkey object (not saved to the database)

        Raises:
            ValueError: Verification failed
        """
        expected_challenge = self._pop_challenge_by_key(f"reg_{username}")
        if not expected_challenge:
            raise ValueError("Challenge not found or expired")

        try:
            verification = verify_registration_response(
                credential=credential,
                expected_challenge=expected_challenge,
                expected_rp_id=self.rp_id,
                expected_origin=self.origin,
            )

            # Build the Passkey object
            passkey = Passkey(
                user_id=0,  # set by the caller
                name=device_name,
                credential_id=self.base64url_encode(verification.credential_id),
                public_key=base64.b64encode(verification.credential_public_key).decode(
                    "utf-8"
                ),
                sign_count=verification.sign_count,
                aaguid=verification.aaguid if verification.aaguid else None,
                backup_eligible=verification.credential_device_type
                == CredentialDeviceType.MULTI_DEVICE,
                backup_state=verification.credential_backed_up,
            )

            logger.info(
                f"Successfully verified registration for {username}, device: {device_name}"
            )
            return passkey

        except Exception as e:
            logger.error(f"Registration verification failed: {e}")
            raise ValueError(f"Invalid registration response: {e!s}") from e

    # ============ Authentication flow ============

    def generate_authentication_options(
        self, username: str, passkeys: list[Passkey]
    ) -> dict:
        """
        Generate WebAuthn authentication options

        Args:
            username: Username
            passkeys: The user's Passkey list (limits usable credentials)

        Returns:
            JSON-serializable authentication options
        """
        allow_credentials = [
            PublicKeyCredentialDescriptor(
                id=self.base64url_decode(pk.credential_id),
                type=PublicKeyCredentialType.PUBLIC_KEY,
                transports=self._parse_transports(pk.transports),
            )
            for pk in passkeys
        ]

        options = generate_authentication_options(
            rp_id=self.rp_id,
            allow_credentials=allow_credentials if allow_credentials else None,
            user_verification=UserVerificationRequirement.PREFERRED,
        )

        self._store_challenge(f"auth_{username}", options.challenge)
        logger.debug("Generated authentication challenge for %s", username)

        return json.loads(options_to_json(options))

    def generate_discoverable_authentication_options(self) -> dict:
        """
        Generate discoverable-credential authentication options (no username needed)

        Returns:
            JSON-serializable authentication options without allowCredentials
        """
        options = generate_authentication_options(
            rp_id=self.rp_id,
            allow_credentials=None,  # Empty = discoverable credentials mode
            user_verification=UserVerificationRequirement.PREFERRED,
        )

        self._store_challenge(
            f"auth_discoverable_{self.base64url_encode(options.challenge)[:16]}",
            options.challenge,
        )
        logger.debug("Generated discoverable authentication challenge")

        return json.loads(options_to_json(options))

    def verify_authentication(
        self, username: str, credential: dict, passkey: Passkey
    ) -> int:
        """
        Verify an authentication response

        Args:
            username: Username
            credential: Credential response from the frontend
            passkey: The corresponding Passkey object

        Returns:
            New sign_count (for updating the database)

        Raises:
            ValueError: Verification failed
        """
        expected_challenge = self._pop_challenge_by_key(f"auth_{username}")
        if not expected_challenge:
            raise ValueError("Challenge not found or expired")

        try:
            credential_public_key = base64.b64decode(passkey.public_key)

            verification = verify_authentication_response(
                credential=credential,
                expected_challenge=expected_challenge,
                expected_rp_id=self.rp_id,
                expected_origin=self.origin,
                credential_public_key=credential_public_key,
                credential_current_sign_count=passkey.sign_count,
            )

            logger.info(f"Successfully verified authentication for {username}")
            return verification.new_sign_count

        except Exception as e:
            logger.error(f"Authentication verification failed: {e}")
            raise ValueError(f"Invalid authentication response: {e!s}") from e

    def verify_discoverable_authentication(
        self, credential: dict, passkey: Passkey
    ) -> int:
        """
        Verify a discoverable-credential authentication response (no username needed)

        Args:
            credential: Credential response from the frontend
            passkey: Passkey object found by credential_id

        Returns:
            New sign_count

        Raises:
            ValueError: Verification failed
        """
        # Pop the challenge the authenticator actually signed over (from
        # clientDataJSON), not just the first stored discoverable challenge —
        # with multiple concurrent discoverable logins in flight, popping by
        # position let one caller consume another caller's challenge.
        try:
            parsed_credential = parse_authentication_credential_json(credential)
            client_data = parse_client_data_json(
                parsed_credential.response.client_data_json
            )
        except Exception as e:
            logger.warning(f"Failed to parse discoverable authentication response: {e}")
            raise ValueError("Invalid authentication response") from e

        expected_challenge = self._pop_challenge_by_value(client_data.challenge)

        if not expected_challenge:
            raise ValueError("Challenge not found or expired")

        try:
            credential_public_key = base64.b64decode(passkey.public_key)

            verification = verify_authentication_response(
                credential=credential,
                expected_challenge=expected_challenge,
                expected_rp_id=self.rp_id,
                expected_origin=self.origin,
                credential_public_key=credential_public_key,
                credential_current_sign_count=passkey.sign_count,
            )

            logger.info("Successfully verified discoverable authentication")
            return verification.new_sign_count

        except Exception as e:
            logger.error(f"Discoverable authentication verification failed: {e}")
            raise ValueError(f"Invalid authentication response: {e!s}") from e

    # ============ Helpers ============

    def _parse_transports(
        self, transports_json: str | None
    ) -> list[AuthenticatorTransport]:
        """Parse the stored transports JSON"""
        if not transports_json:
            return []
        try:
            transport_strings = json.loads(transports_json)
            return [AuthenticatorTransport(t) for t in transport_strings]
        except Exception:
            return []

    def base64url_encode(self, data: bytes) -> str:
        """Base64URL encode (no padding)"""
        return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")

    def base64url_decode(self, data: str) -> bytes:
        """Base64URL decode (restoring padding)"""
        padding = 4 - len(data) % 4
        if padding != 4:
            data += "=" * padding
        return base64.urlsafe_b64decode(data)


# Global store of WebAuthn service instances
# Keyed by "rp_id:origin"; when rp_id/origin are derived from request headers
# (see api/passkey.py) a hostile client could otherwise grow this dict
# without bound, so it is capped as an LRU cache.
_WEBAUTHN_SERVICES_MAX = 8
_webauthn_services: OrderedDict[str, WebAuthnService] = OrderedDict()


def get_webauthn_service(rp_id: str, rp_name: str, origin: str) -> WebAuthnService:
    """
    Get or create a WebAuthnService instance
    Cached to keep challenge state; the cache has limited capacity (LRU eviction)
    """
    key = f"{rp_id}:{origin}"
    if key in _webauthn_services:
        _webauthn_services.move_to_end(key)
        return _webauthn_services[key]
    if len(_webauthn_services) >= _WEBAUTHN_SERVICES_MAX:
        _webauthn_services.popitem(last=False)
    service = WebAuthnService(rp_id, rp_name, origin)
    _webauthn_services[key] = service
    return service
