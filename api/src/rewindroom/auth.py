"""Who is asking, and may they? Every command checks the role here, on the server."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from rewindroom.db import Pool
from rewindroom.models import Role, Session, User
from rewindroom.problems import NotAllowed, NotSignedIn, ProblemError

TOKEN_LIFETIME = timedelta(hours=2)
_ALGORITHM = "HS256"

# Public on purpose: visitors sign in with one click. These accounts guard nothing but demo data.
DEMO_PASSWORD = "rewind-demo"  # noqa: S105
DEMO_USERS: tuple[tuple[str, str, Role], ...] = (
    ("asha@demo.example", "Asha", "operator"),
    ("kabir@demo.example", "Kabir", "operator"),
    ("meera@demo.example", "Meera", "viewer"),
    ("tomas@demo.example", "Tomas", "viewer"),
)


class Auth:
    def __init__(self, pool: Pool, secret: str) -> None:
        self._pool = pool
        self._secret = secret
        # One lane: the free server has a tenth of a CPU, and each check takes 19 MB.
        self._hasher = PasswordHasher(time_cost=2, memory_cost=19_456, parallelism=1)
        self._unknown_user_hash = self._hasher.hash("nobody has this password")

    async def add_demo_users(self) -> None:
        async with self._pool.connection() as conn:
            rows = await (await conn.execute("SELECT email FROM users")).fetchall()
            known = {row["email"] for row in rows}
            for email, name, role in DEMO_USERS:
                if email not in known:
                    await conn.execute(
                        "INSERT INTO users (email, name, role, password_hash) VALUES (%s, %s, %s, %s) "
                        "ON CONFLICT (email) DO NOTHING",
                        (email, name, role, await asyncio.to_thread(self._hasher.hash, DEMO_PASSWORD)),
                    )

    async def sign_in(self, email: str, password: str) -> Session:
        async with self._pool.connection() as conn:
            cursor = await conn.execute("SELECT * FROM users WHERE email = %s", (email.strip().lower(),))
            row = await cursor.fetchone()
        # An unknown address takes as long as a wrong password, so the time gives nothing away.
        password_hash = row["password_hash"] if row else self._unknown_user_hash
        matches = await asyncio.to_thread(self._matches, password_hash, password)
        if row is None or not matches:
            raise ProblemError(NotSignedIn(message="The email or the password is wrong."))
        user = User(**row)
        expires_at = datetime.now(UTC).replace(microsecond=0) + TOKEN_LIFETIME
        token = jwt.encode({"sub": str(user.id), "exp": expires_at}, self._secret, _ALGORITHM)
        return Session(token=token, expires_at=expires_at, user=user)

    def _matches(self, password_hash: str, password: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except VerifyMismatchError:
            return False

    async def user_of(self, token: str) -> User:
        """The role comes from the database, not from the token, so a changed role counts at once."""
        try:
            claims: dict[str, Any] = jwt.decode(
                token, self._secret, algorithms=[_ALGORITHM], options={"require": ["exp", "sub"]}
            )
            user_id = UUID(claims["sub"])
        except (jwt.InvalidTokenError, ValueError) as error:
            raise ProblemError(NotSignedIn(message="Your sign-in has expired. Sign in again.")) from error
        async with self._pool.connection() as conn:
            row = await (await conn.execute("SELECT id, name, role FROM users WHERE id = %s", (user_id,))).fetchone()
        if row is None:
            raise ProblemError(NotSignedIn())
        return User(**row)


_bearer = HTTPBearer(auto_error=False)


async def current_user(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> User:
    if credentials is None:
        raise ProblemError(NotSignedIn())
    auth: Auth = request.app.state.auth
    return await auth.user_of(credentials.credentials)


async def current_operator(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != "operator":
        raise ProblemError(NotAllowed())
    return user


SignedIn = Annotated[User, Depends(current_user)]
Operator = Annotated[User, Depends(current_operator)]
