"""
Слой LLM / текст: контракт (без реализации).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class DialogProcessor(ABC):
    """Классификация и генерация ответа; не знает про браузер."""

    @abstractmethod
    def classify(self, messages: list[dict[str, Any]]) -> Any:
        """Классификация набора сообщений диалога."""

    @abstractmethod
    def generate_reply(
        self,
        messages: list[dict[str, Any]],
        context: dict[str, Any],
    ) -> str:
        """Текст ответа; пустая строка — не отправлять."""
