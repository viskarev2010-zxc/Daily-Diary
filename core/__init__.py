"""Ядро приложения: пути, безопасность, системные утилиты."""

from core.paths import APP_NAME, PROJECT_DIR, data_dir, database_path
from core.security import hash_password, make_salt, verify_password
from core.system_utils import open_folder, reveal_in_explorer

__all__ = [
    "APP_NAME",
    "PROJECT_DIR",
    "data_dir",
    "database_path",
    "hash_password",
    "make_salt",
    "verify_password",
    "open_folder",
    "reveal_in_explorer",
]
