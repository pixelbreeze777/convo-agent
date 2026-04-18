"""
Точка входа: слой Telegram и SessionManager удалены (костяк без транспорта).

Дальше сюда можно подключить CLI, HTTP или новый Telegram-слой.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import yaml  # noqa: E402

from src.logging_config import get_logger, setup_logging  # noqa: E402
from src.storage.db import init_db  # noqa: E402


def main() -> None:
    setup_logging()
    log = get_logger("main")
    config_path = "config/config.yaml"
    if not os.path.isfile(config_path):
        log.error("config_not_found path=%s", config_path)
        sys.exit(1)

    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}

    init_db(config)
    log.info(
        "main_done action=init_db only "
        "(no telegram, no session orchestrator)"
    )


if __name__ == "__main__":
    main()
