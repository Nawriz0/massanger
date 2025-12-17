/* chat.js

AJAX логика чата:
- поллинг сообщений каждые 3 секунды
- индикатор "печатает..." через POST /api/typing/<chat_id>
- уведомления о новых сообщениях через изменение title
*/

(() => {
  const messagesEl = document.getElementById("messages");
  const formEl = document.getElementById("sendForm");
  const inputEl = document.getElementById("messageText");
  const typingEl = document.getElementById("typingIndicator");
  const statusEl = document.getElementById("chatStatus");

  if (!messagesEl || !formEl || !inputEl) return;

  const recipientId = Number(messagesEl.dataset.recipientId);
  let chatId = messagesEl.dataset.chatId ? Number(messagesEl.dataset.chatId) : null;
  const meId = Number(messagesEl.dataset.meId);
  const otherName = messagesEl.dataset.otherName;

  let lastMessageId = Number(messagesEl.dataset.lastMessageId || "0");
  let windowHasFocus = true;
  let unreadPing = 0;
  const baseTitle = document.title;

  function escapeHtml(str) {
    return str
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function formatTime(iso) {
    try {
      const d = new Date(iso);
      return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    } catch {
      return "";
    }
  }

  function scrollToBottom() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function appendMessage(m) {
    const row = document.createElement("div");
    row.className = "msg-row " + (m.sender_id === meId ? "me" : "them");

    const bubble = document.createElement("div");
    bubble.className = "bubble";

    const text = document.createElement("div");
    text.className = "text";
    text.innerHTML = escapeHtml(m.text);

    const meta = document.createElement("div");
    meta.className = "meta";

    let metaText = formatTime(m.timestamp);
    if (m.sender_id === meId) {
      metaText += m.read ? " • прочитано" : " • доставлено";
    }
    meta.textContent = metaText;

    bubble.appendChild(text);
    bubble.appendChild(meta);
    row.appendChild(bubble);
    messagesEl.appendChild(row);
  }

  async function fetchMessages() {
    const url = `/api/chat/${recipientId}/messages?since_id=${lastMessageId}`;
    const res = await fetch(url, { headers: { "Accept": "application/json" } });
    if (!res.ok) return;
    const data = await res.json();

    if (data.chat_id && !chatId) {
      chatId = Number(data.chat_id);
      messagesEl.dataset.chatId = String(chatId);
    }

    if (typeof data.typing === "boolean") {
      typingEl.classList.toggle("d-none", !data.typing);
    }

    if (!Array.isArray(data.messages)) return;
    if (data.messages.length === 0) return;

    const wasAtBottom = (messagesEl.scrollTop + messagesEl.clientHeight) >= (messagesEl.scrollHeight - 20);

    for (const m of data.messages) {
      appendMessage(m);
      if (m.id > lastMessageId) lastMessageId = m.id;
    }

    if (wasAtBottom) scrollToBottom();

    // Уведомление в title, если пришло новое и вкладка не в фокусе
    const newIncoming = data.messages.some(m => m.sender_id !== meId);
    if (newIncoming && !windowHasFocus) {
      unreadPing += 1;
      document.title = `(${unreadPing}) Новые сообщения от ${otherName}`;
    }
  }

  async function sendMessage(text) {
    const res = await fetch("/api/message", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Accept": "application/json",
      },
      body: JSON.stringify({ recipient_id: recipientId, text })
    });

    const data = await res.json().catch(() => null);
    if (!res.ok) {
      alert((data && data.error) ? data.error : "Ошибка отправки");
      return;
    }

    // Сообщение создаёт чат (если его ещё не было)
    if (data && data.message) {
      appendMessage(data.message);
      lastMessageId = Math.max(lastMessageId, data.message.id);
      if (chatId == null && data.message.chat_id) {
        chatId = Number(data.message.chat_id);
        messagesEl.dataset.chatId = String(chatId);
      }
      scrollToBottom();
    }
  }

  // Поллинг обновлений контактов/статуса: здесь делаем минимально
  async function refreshStatus() {
    // Получаем список контактов и обновляем строку статуса (онлайн/last_seen) для текущего собеседника
    const res = await fetch("/api/contacts", { headers: { "Accept": "application/json" } });
    if (!res.ok) return;
    const data = await res.json();
    if (!data || !Array.isArray(data.users)) return;
    const u = data.users.find(x => Number(x.id) === recipientId);
    if (!u) return;
    if (statusEl) {
      statusEl.textContent = u.online ? "Онлайн" : "Оффлайн";
      statusEl.className = u.online ? "text-success" : "text-muted";
    }
  }

  let typingTimer = null;
  async function pingTyping() {
    if (!chatId) return; // пока чата нет — нечего пинговать
    await fetch(`/api/typing/${chatId}`, {
      method: "POST",
      headers: { "Accept": "application/json" }
    }).catch(() => null);
  }

  inputEl.addEventListener("input", () => {
    // Пинг "печатает" не чаще раза в ~900мс
    if (typingTimer) return;
    typingTimer = setTimeout(() => {
      typingTimer = null;
    }, 900);
    pingTyping();
  });

  formEl.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = inputEl.value.trim();
    if (!text) return;
    inputEl.value = "";
    await sendMessage(text);
  });

  window.addEventListener("focus", () => {
    windowHasFocus = true;
    unreadPing = 0;
    document.title = baseTitle;
  });
  window.addEventListener("blur", () => {
    windowHasFocus = false;
  });

  // Старт
  fetchMessages().then(scrollToBottom).catch(() => null);
  refreshStatus().catch(() => null);

  setInterval(() => {
    fetchMessages().catch(() => null);
  }, 3000);

  setInterval(() => {
    refreshStatus().catch(() => null);
  }, 6000);
})();

