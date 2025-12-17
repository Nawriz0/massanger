# Messenger-PA (Flask + SQLite)

Готовый мини‑мессенджер для деплоя на **PythonAnywhere**.

Особенности:

- Flask + SQLite + SQLAlchemy
- Без WebSocket: **AJAX поллинг каждые 3 секунды**
- Регистрация и авторизация
- Личные чаты (1‑на‑1), чат создаётся автоматически при первом сообщении
- Онлайн/оффлайн + время последней активности
- Индикатор **«печатает…»**
- Уведомления о новых сообщениях через изменение **title** вкладки
- Bootstrap 5 (CDN), адаптивно для мобильных

## Предустановленные пользователи

- `user1 / pass1`
- `user2 / pass2`

---

## 1) Локальная установка и запуск

### Windows (cmd/PowerShell)

```bash
cd messenger-pa
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python setup_database.py
python app.py
```

Откройте в браузере: `http://127.0.0.1:5000`

### Linux/macOS

```bash
cd messenger-pa
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python setup_database.py
python app.py
```

---

## 2) Как тестировать в двух браузерах

1. Откройте **Chrome** и зайдите под `user1/pass1`.
2. Откройте **Firefox** (или режим инкогнито) и зайдите под `user2/pass2`.
3. Напишите сообщения друг другу — увидите обновления через поллинг.

---

## 3) Деплой на PythonAnywhere за 5 минут (пошагово)

### Шаг 1 — Загрузите проект

В PythonAnywhere откройте вкладку **Consoles → Bash** и выполните:

```bash
cd ~
git clone <URL-ВАШЕГО-РЕПОЗИТОРИЯ>
cd messenger-pa
```

Если вы загружаете проект не через git, просто убедитесь что папка `messenger-pa` лежит в вашем домашнем каталоге.

### Шаг 2 — Создайте виртуальное окружение и поставьте зависимости

```bash
python3.9 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Шаг 3 — Инициализируйте базу данных

```bash
python setup_database.py
```

После этого рядом появится файл базы данных `messenger.sqlite3`.

### Шаг 4 — Создайте Web app

1. Откройте вкладку **Web**
2. Нажмите **Add a new web app**
3. Выберите **Manual configuration**
4. Выберите **Python 3.9**

### Шаг 5 — Настройте WSGI

На вкладке **Web** найдите файл WSGI (например: `/var/www/<username>_pythonanywhere_com_wsgi.py`) и замените содержимое на:

```python
import sys

path = '/home/<username>/messenger-pa'
if path not in sys.path:
    sys.path.append(path)

from app import application
```

Важно: переменная WSGI должна называться `application` — она уже определена в [`messenger-pa/app.py`](messenger-pa/app.py:1).

### Шаг 6 — Укажите виртуальное окружение

На вкладке **Web** в разделе **Virtualenv** укажите путь:

```
/home/<username>/messenger-pa/.venv
```

### Шаг 7 — (Рекомендуется) SECRET_KEY

В PythonAnywhere можно задать переменные окружения (Web → Environment variables):

- `SECRET_KEY` = любая длинная строка

Есть fallback, но лучше задать свою (см. [`messenger-pa/config.py`](messenger-pa/config.py:1)).

### Шаг 8 — Reload

Нажмите **Reload** на вкладке Web. Перейдите на свой домен PythonAnywhere.

---

## 4) Команды для PythonAnywhere консоли

```bash
cd ~/messenger-pa
source .venv/bin/activate

# пересоздать таблицы и дефолтных пользователей
python setup_database.py

# посмотреть, что файл базы существует
ls -la
```

---

## 5) API эндпоинты (AJAX)

- `GET /api/contacts` — список пользователей
- `POST /api/message` — отправить сообщение `{recipient_id, text}`
- `GET /api/chat/<user_id>/messages?since_id=<id>` — получить новые сообщения
- `GET /api/updates` — количество непрочитанных
- `POST /api/typing/<chat_id>` — событие «печатает…»

---

## Заметки по безопасности

- Пароли хэшируются через `Werkzeug` (`generate_password_hash` / `check_password_hash`).
- SQL-инъекции предотвращаются использованием SQLAlchemy ORM.
- Ошибки API возвращаются с корректными HTTP статусами и JSON.

