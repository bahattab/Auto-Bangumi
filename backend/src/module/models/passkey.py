"""
WebAuthn Passkey data models
"""

from datetime import UTC, datetime

from pydantic import BaseModel
from sqlmodel import Field, SQLModel


class Passkey(SQLModel, table=True):
    """Database model storing WebAuthn credentials."""

    __tablename__ = "passkey"

    id: int = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)

    # User-friendly name (e.g., "iPhone 15", "MacBook Pro")
    name: str = Field(min_length=1, max_length=64)

    # Core WebAuthn fields
    credential_id: str = Field(unique=True, index=True)  # Base64URL encoded
    public_key: str  # CBOR encoded public key, Base64 stored
    sign_count: int = Field(default=0)  # Guards against cloning attacks

    # Optional device info
    aaguid: str | None = None  # Authenticator AAGUID
    transports: str | None = None  # JSON array: ["usb", "nfc", "ble", "internal"]

    # Audit fields
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    last_used_at: datetime | None = None

    # Backup state (multi-device credential or not, e.g. iCloud Keychain)
    backup_eligible: bool = Field(default=False)
    backup_state: bool = Field(default=False)


class PasskeyCreate(BaseModel):
    """Request model for creating a Passkey."""

    name: str = Field(min_length=1, max_length=64)
    # WebAuthn response after registration
    attestation_response: dict


class PasskeyList(BaseModel):
    """Passkey list returned to the frontend (no sensitive data)."""

    id: int
    name: str
    created_at: datetime
    last_used_at: datetime | None
    backup_eligible: bool
    aaguid: str | None


class PasskeyDelete(BaseModel):
    """Delete Passkey request."""

    passkey_id: int


class PasskeyAuthStart(BaseModel):
    """Passkey authentication start request."""

    username: str | None = None  # Optional for discoverable credentials


class PasskeyAuthFinish(BaseModel):
    """Passkey authentication finish request."""

    username: str | None = None  # Optional for discoverable credentials
    credential: dict
