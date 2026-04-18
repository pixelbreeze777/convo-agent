"""
Настройка логирования: дата и время до секунды, строгий формат, без эмодзи.
"""
import logging
import sys

FORMAT = "[%(asctime)s] %(levelname)s | %(name)s | %(message)s"
DATE_FMT = "%Y-%m-%d %H:%M:%S"


def setup_logging(level: int = logging.INFO) -> None:
    """Настраивает вывод логов в консоль с фиксированным форматом."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    formatter = logging.Formatter(FORMAT, datefmt=DATE_FMT)
    handler.setFormatter(formatter)
    root = logging.getLogger("linked_bot")
    root.setLevel(level)
    root.handlers.clear()
    root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Возвращает логгер с именем linked_bot.<name>."""
    return logging.getLogger("linked_bot." + name)
