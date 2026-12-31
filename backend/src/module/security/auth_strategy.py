"""
Authentication strategy abstraction layer
Unifies password and Passkey authentication under the strategy pattern
"""

from abc import ABC, abstractmethod

from sqlalchemy import text
from sqlmodel import select

from module.database.engine import async_session_factory
from module.database.passkey import PasskeyDatabase
from module.models import ResponseModel
from module.models.user import User


class AuthStrategy(ABC):
    """Base class for authentication strategies"""

    @abstractmethod
    async def authenticate(
        self, username: str | None, credential: dict
    ) -> ResponseModel:
        """
        Perform authentication

        Args:
            username: Username (optional, for discoverable credential mode)
            credential: Authentication credential (password or WebAuthn response)

        Returns:
            ResponseModel with status and user info
        """


class PasskeyAuthStrategy(AuthStrategy):
    """Passkey authentication strategy"""

    def __init__(self, webauthn_service):
        self.webauthn_service = webauthn_service

    async def authenticate(
        self, username: str | None, credential: dict
    ) -> ResponseModel:
        """
        Authenticate with a WebAuthn Passkey

        Args:
            username: Username (optional). If None, discoverable credential mode is
                used
            credential: WebAuthn credential response
        """
        async with async_session_factory() as session:
            passkey_db = PasskeyDatabase(session)

            # 1. Extract credential_id
            try:
                raw_id = credential.get("rawId")
                if not raw_id:
                    raise ValueError("Missing credential ID")

                credential_id_str = self.webauthn_service.base64url_encode(
                    self.webauthn_service.base64url_decode(raw_id)
                )
            except Exception:
                return ResponseModel(
                    status_code=401,
                    status=False,
                    msg_en="Invalid passkey credential",
                    msg_zh="Passkey 凭证无效",
                )

            # Passkey verification updates the signature counter. Acquire the
            # SQLite write snapshot before loading the credential so a
            # concurrent writer cannot commit between SELECT and UPDATE and
            # trigger a WAL snapshot-upgrade failure (or race the counter).
            await session.execute(text("BEGIN IMMEDIATE"))

            # 2. Look up the passkey
            passkey = await passkey_db.get_passkey_by_credential_id(credential_id_str)
            if not passkey:
                return ResponseModel(
                    status_code=401,
                    status=False,
                    msg_en="Passkey not found",
                    msg_zh="未找到 Passkey",
                )

            # 3. Fetch the user
            result = await session.execute(
                select(User).where(User.id == passkey.user_id)
            )
            user = result.scalar_one_or_none()
            if not user or not user.enabled:
                return ResponseModel(
                    status_code=401,
                    status=False,
                    msg_en="User not found",
                    msg_zh="用户不存在",
                )
            if user.id is None:
                return ResponseModel(
                    status_code=401,
                    status=False,
                    msg_en="User is not available",
                    msg_zh="用户不可用",
                )

            # 4. If username is given, check consistency
            if username and user.username != username:
                return ResponseModel(
                    status_code=401,
                    status=False,
                    msg_en="Passkey does not belong to specified user",
                    msg_zh="Passkey 不属于指定用户",
                )

            # 5. Verify the WebAuthn signature
            try:
                if username:
                    # Username-based mode
                    new_sign_count = self.webauthn_service.verify_authentication(
                        username, credential, passkey
                    )
                else:
                    # Discoverable credentials mode
                    new_sign_count = (
                        self.webauthn_service.verify_discoverable_authentication(
                            credential, passkey
                        )
                    )

                # 6. Update the usage record
                await passkey_db.update_passkey_usage(passkey, new_sign_count)

                return ResponseModel(
                    status_code=200,
                    status=True,
                    msg_en="Login successfully with passkey",
                    msg_zh="通过 Passkey 登录成功",
                    data={
                        "user_id": user.id,
                        "username": user.username,
                        "credential_id": credential_id_str,
                    },
                )

            except ValueError as e:
                return ResponseModel(
                    status_code=401,
                    status=False,
                    msg_en=f"Passkey verification failed: {e!s}",
                    msg_zh=f"Passkey 验证失败: {e!s}",
                )
