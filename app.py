"""app.py

Мини-мессенджер на Flask + SQLite, готовый для деплоя на PythonAnywhere.

Требования:
- без WebSocket, обновления через AJAX поллинг
- личные чаты (1-на-1)
- статусы онлайн/оффлайн
"""

from __future__ import annotations

import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from flask import (
    Flask,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import (
    LoginManager,
    UserMixin,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

import config


def utcnow() -> datetime:
    """Текущее время в UTC (timezone-aware)."""

    return datetime.now(timezone.utc)


# --- Flask / SQLAlchemy ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["SECRET_KEY"] = config.SECRET_KEY
app.config["SQLALCHEMY_DATABASE_URI"] = config.SQLALCHEMY_DATABASE_URI
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = config.SQLALCHEMY_TRACK_MODIFICATIONS

db = SQLAlchemy(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"


# --- Models ---
class User(db.Model, UserMixin):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)

    online = db.Column(db.Boolean, default=False, nullable=False)
    last_seen = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class Chat(db.Model):
    __tablename__ = "chats"

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class ChatMember(db.Model):
    __tablename__ = "chat_members"

    chat_id = db.Column(db.Integer, db.ForeignKey("chats.id"), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)

    chat = db.relationship("Chat", backref=db.backref("members", lazy="dynamic"))
    user = db.relationship("User")


class Message(db.Model):
    __tablename__ = "messages"

    id = db.Column(db.Integer, primary_key=True)
    chat_id = db.Column(db.Integer, db.ForeignKey("chats.id"), nullable=False, index=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    text = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    read = db.Column(db.Boolean, default=False, nullable=False)

    chat = db.relationship("Chat", backref=db.backref("messages", lazy="dynamic"))
    sender = db.relationship("User")


# --- Typing status (in-memory) ---
# Для PythonAnywhere обычно используется 1 процесс WSGI; в таком случае этого достаточно.
# Ключ: (chat_id, user_id) -> время последнего "печатает".
_typing_lock = threading.Lock()
_typing_events: Dict[Tuple[int, int], datetime] = {}


def set_typing(chat_id: int, user_id: int) -> None:
    with _typing_lock:
        _typing_events[(chat_id, user_id)] = utcnow()


def is_user_typing(chat_id: int, user_id: int) -> bool:
    """True если пользователь "печатает" (было событие недавно)."""

    with _typing_lock:
        t = _typing_events.get((chat_id, user_id))
    if not t:
        return False
    return (utcnow() - t).total_seconds() <= config.TYPING_TTL_SECONDS


# --- Auth ---
@login_manager.user_loader
def load_user(user_id: str) -> Optional[User]:
    try:
        return db.session.get(User, int(user_id))
    except Exception:
        return None


@app.before_request
def touch_last_seen() -> None:
    """Обновляем last_seen на каждом запросе, чтобы статус онлайн был актуальным."""

    if current_user.is_authenticated:
        try:
            u = db.session.get(User, current_user.id)
            if u:
                u.last_seen = utcnow()
                u.online = True
                db.session.commit()
        except Exception:
            # Здесь не валим запрос, чтобы не ломать приложение из-за временной ошибки БД.
            db.session.rollback()


# --- Helpers ---
def ensure_default_users() -> None:
    """Создаёт двух пользователей user1/pass1 и user2/pass2 если их ещё нет."""

    for username, password in [("user1", "pass1"), ("user2", "pass2")]:
        exists = User.query.filter_by(username=username).first()
        if not exists:
            u = User(username=username, online=False, last_seen=utcnow())
            u.set_password(password)
            db.session.add(u)
    db.session.commit()


def get_or_create_private_chat(user_a_id: int, user_b_id: int) -> Chat:
    """Возвращает существующий личный чат или создаёт новый."""

    if user_a_id == user_b_id:
        raise ValueError("Нельзя создать чат с самим собой")

    # Находим чат, в котором есть оба участника.
    # Условие: chat_id встречается в chat_members для обоих user_id.
    sub_a = db.session.query(ChatMember.chat_id).filter(ChatMember.user_id == user_a_id).subquery()
    sub_b = db.session.query(ChatMember.chat_id).filter(ChatMember.user_id == user_b_id).subquery()
    chat = Chat.query.filter(Chat.id.in_(sub_a)).filter(Chat.id.in_(sub_b)).first()

    if chat:
        return chat

    chat = Chat(created_at=utcnow())
    db.session.add(chat)
    db.session.flush()  # получаем chat.id

    db.session.add(ChatMember(chat_id=chat.id, user_id=user_a_id))
    db.session.add(ChatMember(chat_id=chat.id, user_id=user_b_id))
    db.session.commit()
    return chat


def other_user_in_chat(chat_id: int, me_id: int) -> Optional[int]:
    member = (
        ChatMember.query.filter(ChatMember.chat_id == chat_id)
        .filter(ChatMember.user_id != me_id)
        .first()
    )
    return member.user_id if member else None


def is_online(user: User) -> bool:
    # Чтобы не зависеть строго от флага online, учитываем last_seen.
    if not user.last_seen:
        return False
    return (utcnow() - user.last_seen).total_seconds() <= config.ONLINE_TTL_SECONDS


def human_last_seen(dt: Optional[datetime]) -> str:
    if not dt:
        return "неизвестно"
    delta = utcnow() - dt
    sec = int(delta.total_seconds())
    if sec < 5:
        return "только что"
    if sec < 60:
        return f"{sec} сек назад"
    minutes = sec // 60
    if minutes < 60:
        return f"{minutes} мин назад"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} ч назад"
    days = hours // 24
    return f"{days} дн назад"


@app.context_processor
def inject_helpers() -> Dict[str, Any]:
    return {
        "is_online": is_online,
        "human_last_seen": human_last_seen,
        "APP_NAME": "Messenger-PA",
    }


# --- Pages ---
@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("contacts"))
    return render_template("index.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("contacts"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        if not username or not password:
            return render_template("login.html", error="Введите логин и пароль"), 400

        user = User.query.filter_by(username=username).first()
        if not user or not user.check_password(password):
            return render_template("login.html", error="Неверный логин или пароль"), 401

        login_user(user)
        # отметим онлайн
        user.online = True
        user.last_seen = utcnow()
        db.session.commit()
        return redirect(url_for("contacts"))

    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("contacts"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        password2 = request.form.get("password2") or ""

        if not username or not password:
            return render_template("register.html", error="Заполните все поля"), 400
        if password != password2:
            return render_template("register.html", error="Пароли не совпадают"), 400
        if len(username) < 3:
            return render_template("register.html", error="Логин слишком короткий"), 400

        exists = User.query.filter_by(username=username).first()
        if exists:
            return render_template("register.html", error="Такой пользователь уже существует"), 409

        u = User(username=username, online=False, last_seen=utcnow())
        u.set_password(password)
        db.session.add(u)
        db.session.commit()
        login_user(u)
        u.online = True
        u.last_seen = utcnow()
        db.session.commit()
        return redirect(url_for("contacts"))

    return render_template("register.html")


@app.route("/logout")
@login_required
def logout():
    try:
        u = db.session.get(User, current_user.id)
        if u:
            u.online = False
            u.last_seen = utcnow()
            db.session.commit()
    except Exception:
        db.session.rollback()

    logout_user()
    return redirect(url_for("index"))


@app.route("/contacts")
@login_required
def contacts():
    q = (request.args.get("q") or "").strip().lower()

    users_q = User.query.filter(User.id != current_user.id)
    if q:
        users_q = users_q.filter(User.username.ilike(f"%{q}%"))
    users = users_q.order_by(User.username.asc()).all()

    return render_template("contacts.html", users=users, q=q)


@app.route("/chat/<int:user_id>")
@login_required
def chat(user_id: int):
    if user_id == current_user.id:
        abort(400)

    other = db.session.get(User, user_id)
    if not other:
        abort(404)

    # Чат может ещё не существовать — будет создан при первом сообщении.
    chat_obj: Optional[Chat] = None
    try:
        sub_a = db.session.query(ChatMember.chat_id).filter(ChatMember.user_id == current_user.id).subquery()
        sub_b = db.session.query(ChatMember.chat_id).filter(ChatMember.user_id == other.id).subquery()
        chat_obj = Chat.query.filter(Chat.id.in_(sub_a)).filter(Chat.id.in_(sub_b)).first()
    except Exception:
        db.session.rollback()

    return render_template(
        "chat.html",
        other=other,
        chat_id=(chat_obj.id if chat_obj else None),
    )


# --- API (AJAX) ---
@app.get("/api/contacts")
@login_required
def api_contacts():
    users = User.query.filter(User.id != current_user.id).order_by(User.username.asc()).all()
    payload = []
    for u in users:
        payload.append(
            {
                "id": u.id,
                "username": u.username,
                "online": is_online(u),
                "last_seen": u.last_seen.isoformat() if u.last_seen else None,
            }
        )
    return jsonify({"users": payload}), 200


@app.post("/api/message")
@login_required
def api_message():
    data = request.get_json(silent=True) or {}
    recipient_id = data.get("recipient_id")
    text = (data.get("text") or "").strip()

    if not recipient_id or not isinstance(recipient_id, int):
        return jsonify({"error": "recipient_id обязателен"}), 400
    if not text:
        return jsonify({"error": "Пустое сообщение"}), 400
    if recipient_id == current_user.id:
        return jsonify({"error": "Нельзя писать самому себе"}), 400

    recipient = db.session.get(User, recipient_id)
    if not recipient:
        return jsonify({"error": "Пользователь не найден"}), 404

    try:
        chat_obj = get_or_create_private_chat(current_user.id, recipient_id)
        msg = Message(
            chat_id=chat_obj.id,
            sender_id=current_user.id,
            text=text,
            timestamp=utcnow(),
            read=False,
        )
        db.session.add(msg)
        db.session.commit()

        return (
            jsonify(
                {
                    "message": {
                        "id": msg.id,
                        "chat_id": msg.chat_id,
                        "sender_id": msg.sender_id,
                        "text": msg.text,
                        "timestamp": msg.timestamp.isoformat(),
                        "read": msg.read,
                    }
                }
            ),
            201,
        )
    except ValueError as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 400
    except Exception:
        db.session.rollback()
        return jsonify({"error": "Ошибка отправки"}), 500


@app.get("/api/chat/<int:user_id>/messages")
@login_required
def api_chat_messages(user_id: int):
    if user_id == current_user.id:
        return jsonify({"error": "Нельзя открыть чат с собой"}), 400
    other = db.session.get(User, user_id)
    if not other:
        return jsonify({"error": "Пользователь не найден"}), 404

    since_id_raw = request.args.get("since_id")
    since_id = 0
    if since_id_raw:
        try:
            since_id = int(since_id_raw)
        except ValueError:
            return jsonify({"error": "since_id должен быть числом"}), 400

    # Чат может не существовать (пока не было сообщений)
    chat_obj: Optional[Chat] = None
    try:
        sub_a = db.session.query(ChatMember.chat_id).filter(ChatMember.user_id == current_user.id).subquery()
        sub_b = db.session.query(ChatMember.chat_id).filter(ChatMember.user_id == other.id).subquery()
        chat_obj = Chat.query.filter(Chat.id.in_(sub_a)).filter(Chat.id.in_(sub_b)).first()
    except Exception:
        db.session.rollback()

    if not chat_obj:
        return jsonify({"chat_id": None, "messages": [], "typing": False}), 200

    msgs = (
        Message.query.filter_by(chat_id=chat_obj.id)
        .filter(Message.id > since_id)
        .order_by(Message.id.asc())
        .all()
    )

    # Отмечаем входящие сообщения как прочитанные
    try:
        for m in msgs:
            if m.sender_id != current_user.id and not m.read:
                m.read = True
        db.session.commit()
    except Exception:
        db.session.rollback()

    payload = []
    for m in msgs:
        payload.append(
            {
                "id": m.id,
                "chat_id": m.chat_id,
                "sender_id": m.sender_id,
                "text": m.text,
                "timestamp": m.timestamp.isoformat(),
                "read": m.read,
            }
        )

    typing = is_user_typing(chat_obj.id, other.id)
    return jsonify({"chat_id": chat_obj.id, "messages": payload, "typing": typing}), 200


@app.get("/api/updates")
@login_required
def api_updates():
    """Проверка новых сообщений для уведомлений.

    Возвращает число непрочитанных сообщений для текущего пользователя.
    """

    # Все чаты, где участвует пользователь
    my_chat_ids = db.session.query(ChatMember.chat_id).filter(ChatMember.user_id == current_user.id).subquery()

    unread_count = (
        Message.query.filter(Message.chat_id.in_(my_chat_ids))
        .filter(Message.sender_id != current_user.id)
        .filter(Message.read.is_(False))
        .count()
    )

    return jsonify({"unread_count": unread_count}), 200


@app.post("/api/typing/<int:chat_id>")
@login_required
def api_typing(chat_id: int):
    """Событие "печатает". Клиент шлёт его при вводе текста."""

    # Проверяем что пользователь действительно участник чата
    member = ChatMember.query.filter_by(chat_id=chat_id, user_id=current_user.id).first()
    if not member:
        return jsonify({"error": "Нет доступа к этому чату"}), 403

    set_typing(chat_id, current_user.id)
    return jsonify({"ok": True}), 200


# --- App init ---
with app.app_context():
    db.create_all()
    ensure_default_users()


# Для PythonAnywhere удобно иметь переменную application
application = app


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=True)

