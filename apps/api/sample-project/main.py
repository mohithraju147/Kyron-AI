"""Sample demo application for testing AI IDE indexing."""

from dataclasses import dataclass
from typing import Optional


@dataclass
class User:
    id: int
    email: str
    name: str


class AuthService:
    def __init__(self):
        self._users: dict[str, User] = {}

    def register(self, email: str, name: str) -> User:
        user = User(id=len(self._users) + 1, email=email, name=name)
        self._users[email] = user
        return user

    def authenticate(self, email: str, password: str) -> Optional[User]:
        return self._users.get(email)


def create_app():
    auth = AuthService()
    return auth
