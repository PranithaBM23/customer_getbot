(() => {
  const app = document.getElementById("chat-app");
  if (!app) return;

  const form = document.getElementById("chat-form");
  const input = document.getElementById("chat-message");
  const list = document.getElementById("message-list");
  const typing = document.getElementById("typing-indicator");
  const errorBox = document.getElementById("chat-error");
  const sendButton = form.querySelector('button[type="submit"]');
  const csrfToken = document.querySelector('meta[name="csrf-token"]').content;

  function appendMessage(sender, text, intent) {
    const article = document.createElement("article");
    article.className = `message message-${sender}`;

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = sender === "customer" ? "Y" : "B";

    const content = document.createElement("div");
    content.className = "message-content";
    const meta = document.createElement("div");
    meta.className = "message-meta";
    const name = document.createElement("strong");
    name.textContent = sender === "customer" ? "You" : "Bluebird assistant";
    const time = document.createElement("time");
    time.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    meta.append(name, time);

    const body = document.createElement("div");
    body.className = "message-text";
    body.textContent = text;
    content.append(meta, body);
    if (intent) {
      const label = document.createElement("small");
      label.className = "intent-label";
      label.textContent = `Detected: ${intent.replaceAll("_", " ")}`;
      content.append(label);
    }
    article.append(avatar, content);
    list.insertBefore(article, typing);
    list.scrollTop = list.scrollHeight;
  }

  input.addEventListener("input", () => {
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 120)}px`;
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message) {
      input.focus();
      return;
    }

    errorBox.hidden = true;
    appendMessage("customer", message);
    input.value = "";
    input.style.height = "auto";
    typing.hidden = false;
    list.scrollTop = list.scrollHeight;
    sendButton.disabled = true;

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfToken,
        },
        body: JSON.stringify({
          conversation_id: Number(app.dataset.conversationId),
          message,
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Your message could not be sent.");
      await new Promise((resolve) => window.setTimeout(resolve, 350));
      typing.hidden = true;
      appendMessage("bot", result.response, result.intent);
      if (result.escalated && result.ticket_id) {
        const notice = document.createElement("div");
        notice.className = "ticket-notice";
        notice.textContent = `Support ticket ${result.ticket_id} created`;
        list.append(notice);
      }
    } catch (error) {
      typing.hidden = true;
      errorBox.textContent = error.message || "A connection error occurred. Please try again.";
      errorBox.hidden = false;
    } finally {
      sendButton.disabled = false;
      input.focus();
    }
  });
})();
