"""config.py

Настройки приложения.
Важно для PythonAnywhere:
- используем относительные пути от папки проекта
- SECRET_KEY берём из переменной окружения, но есть fallback
"""

from __future__ import annotations

import os


BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# SQLite файл лежит рядом с app.py, внутри папки проекта
DB_PATH = os.path.join(BASE_DIR, "messenger.sqlite3")
SQLALCHEMY_DATABASE_URI = f"sqlite:///{DB_PATH}"

SQLALCHEMY_TRACK_MODIFICATIONS = False

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")

# Настройка «когда считать пользователя оффлайн», если давно не было активности
ONLINE_TTL_SECONDS = int(os.environ.get("ONLINE_TTL_SECONDS", "25"))

# Сколько секунд показывать индикатор "печатает..." после последнего события
TYPING_TTL_SECONDS = int(os.environ.get("TYPING_TTL_SECONDS", "6"))

