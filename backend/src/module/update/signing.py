"""Update package signature verification (ed25519).

Trust chain: CI signs ``update-bundle-*.zip`` with the private key (GitHub Secret
``UPDATE_SIGNING_KEY``); the public key ships with the image
(``/app/ab_update_pubkey.pem``, somewhere the overlay cannot replace).
``apply_update`` verifies before unpacking (fail early), and ``boot_overlay``
re-verifies the retained zip on every start (the security boundary: the apply-time
check runs in module code that may already be overlaid, so it cannot be final).

Signature format: ed25519 over all bytes of the zip; ``.sig`` holds base64 text.
"""

import base64
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

# Relative to the runtime cwd (/app in the container, backend/src in development).
DEFAULT_PUBKEY_PATH = Path("ab_update_pubkey.pem")


def verify_bundle_signature(
    bundle_path: Path, signature_b64: str, pubkey_path: Path
) -> bool:
    """Verify the bundle's ed25519 signature with the PEM public key at pubkey_path.

    Any failure (missing/corrupt key, bad signature format, verification failure,
    cryptography unavailable) returns False: the caller must reject the package.
    """
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
    except ImportError:
        logger.error("cryptography unavailable; refusing unverified bundle")
        return False

    try:
        public_key = load_pem_public_key(pubkey_path.read_bytes())
        if not isinstance(public_key, Ed25519PublicKey):
            logger.error("pubkey is not ed25519; refusing bundle")
            return False
        signature = base64.b64decode(signature_b64.strip(), validate=True)
        public_key.verify(signature, bundle_path.read_bytes())
        return True
    except InvalidSignature:
        logger.error("bundle signature verification FAILED")
        return False
    except Exception as exc:
        logger.error("cannot verify bundle signature: %s", exc)
        return False
