"""setup_database.py

Скрипт для инициализации базы данных и создания предустановленных пользователей.

Запуск:
    python setup_database.py
"""

from __future__ import annotations

from app import app, db, ensure_default_users


def main() -> None:
    with app.app_context():
        db.create_all()
        ensure_default_users()
        # В Windows-консоли кодировка может быть cp866/cp1251, поэтому выводим ASCII.
        print("OK: Database initialized. Default users created (user1/user2).")


if __name__ == "__main__":
    main()

