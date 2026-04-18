"""
Конфиг приложения: контейнер настроек (без загрузки с диска).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class AppSettings:
    """Снимок настроек; парсинг ``config.yaml`` подключим позже."""

    raw: dict[str, Any]
