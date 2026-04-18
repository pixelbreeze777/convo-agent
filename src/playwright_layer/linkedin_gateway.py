"""
Слой Playwright / браузер: контракт доступа к LinkedIn (без реализации).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class LinkedInGateway(ABC):
    """Только браузер и действия на LinkedIn; не знает про LLM и БД."""

    @abstractmethod
    async def get_unread_dialogs(self) -> list[Any]:
        """Список непрочитанных диалогов (идентификаторы / метаданные)."""

    @abstractmethod
    async def get_messages(self, dialog_id: str) -> list[Any]:
        """Сообщения одного диалога по ``dialog_id``."""

    @abstractmethod
    async def send_message(self, dialog_id: str, text: str) -> bool:
        """Отправить ``text`` в диалог ``dialog_id``."""

    @abstractmethod
    async def fetch_invitations(self) -> int:
        """Сколько входящих приглашений в сеть (только подсчёт)."""

    @abstractmethod
    async def accept_invitations(self, max_accept: int) -> int:
        """Принять до ``max_accept`` приглашений; вернуть сколько принято."""
