const quoteText = document.getElementById("quote-text");
const quoteAuthor = document.getElementById("quote-author");
const quoteCard = document.getElementById("quote-card");
const generateButton = document.getElementById("generate-button");
const historyList = document.getElementById("history-list");
const historySearch = document.getElementById("history-search");
const toastRegion = document.getElementById("toast-region");
let historyItems = [];
const apiBaseUrl = (window.QUOTEFLOW_API_BASE_URL || "").replace(/\/+$/, "");
const githubPagesNeedsApi = window.location.hostname.endsWith(".github.io") && !apiBaseUrl;

function apiUrl(path) {
  return apiBaseUrl ? `${apiBaseUrl}${path}` : path;
}

function showToast(message, type = "success") {
  const toast = document.createElement("div");
  toast.className = `toast${type === "error" ? " error" : ""}`;
  toast.textContent = message;
  toastRegion.appendChild(toast);
  window.setTimeout(() => toast.remove(), 3600);
}

async function fetchJson(url, options = {}) {
  const response = await fetch(apiUrl(url), options);
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error("The server returned an unexpected response. Please try again.");
  }
  if (!response.ok || payload.success !== true) {
    throw new Error(payload.error?.message || "Something went wrong. Please try again.");
  }
  return payload;
}

function formatDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Date unavailable";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function renderHistory() {
  const query = historySearch.value.trim().toLocaleLowerCase();
  const matches = historyItems.filter((item) =>
    `${item.text} ${item.author}`.toLocaleLowerCase().includes(query),
  );
  historyList.replaceChildren();

  if (!matches.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    const icon = document.createElement("span");
    icon.className = "empty-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = query ? "⌕" : "✧";
    const title = document.createElement("p");
    title.textContent = query ? "No thoughts found" : "Your collection starts here";
    const caption = document.createElement("span");
    caption.textContent = query
      ? "Try another search to explore your saved quotes."
      : "Find a quote you love and it will be saved here.";
    empty.append(icon, title, caption);
    historyList.append(empty);
    return;
  }

  matches.forEach((item, index) => {
    const card = document.createElement("article");
    card.className = "history-card";
    card.style.animationDelay = `${Math.min(index, 8) * 35}ms`;
    const text = document.createElement("p");
    text.className = "history-quote";
    text.textContent = `“${item.text}”`;
    const footer = document.createElement("div");
    footer.className = "history-card-footer";
    const author = document.createElement("span");
    author.className = "history-author";
    author.textContent = `— ${item.author}`;
    const time = document.createElement("time");
    time.className = "history-time";
    time.dateTime = item.fetched_at;
    time.textContent = formatDate(item.fetched_at);
    footer.append(author, time);
    card.append(text, footer);
    historyList.append(card);
  });
}

async function loadHistory() {
  try {
    const payload = await fetchJson("/api/history");
    historyItems = payload.history;
    renderHistory();
  } catch (error) {
    historyList.replaceChildren();
    showToast(error.message, "error");
  }
}

async function loadStats() {
  try {
    const payload = await fetchJson("/api/stats");
    document.getElementById("stats-total").textContent = payload.total.toLocaleString();
  } catch (error) {
    showToast(error.message, "error");
  }
}

async function generateQuote() {
  if (githubPagesNeedsApi) {
    showToast("Connect the Flask backend in static/js/config.js to generate quotes.", "error");
    return;
  }

  generateButton.disabled = true;
  generateButton.classList.add("is-loading");
  generateButton.setAttribute("aria-busy", "true");
  try {
    const payload = await fetchJson("/api/quote", { method: "POST" });
    quoteText.textContent = payload.quote.text;
    quoteAuthor.textContent = `— ${payload.quote.author}`;
    quoteCard.classList.remove("is-changing");
    void quoteCard.offsetWidth;
    quoteCard.classList.add("is-changing");
    if (payload.duplicate) {
      showToast("You've found a favorite again — this quote is already in your collection.");
    } else {
      showToast("A new thought has been added to your collection.");
    }
    await Promise.all([loadHistory(), loadStats()]);
  } catch (error) {
    showToast(error.message, "error");
  } finally {
    generateButton.disabled = false;
    generateButton.classList.remove("is-loading");
    generateButton.removeAttribute("aria-busy");
  }
}

function currentQuote() {
  return `${quoteText.textContent} ${quoteAuthor.textContent}`.trim();
}

document.getElementById("copy-button").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(currentQuote());
    showToast("Quote copied to your clipboard.");
  } catch {
    showToast("Clipboard access isn't available in this browser.", "error");
  }
});

document.getElementById("share-button").addEventListener("click", async () => {
  const text = currentQuote();
  try {
    if (navigator.share) {
      await navigator.share({ title: "A little inspiration from QuoteFlow", text });
    } else if (navigator.clipboard) {
      await navigator.clipboard.writeText(text);
      showToast("Sharing isn't supported here, so the quote was copied instead.");
    } else {
      showToast("Sharing isn't supported in this browser.", "error");
    }
  } catch (error) {
    if (error.name !== "AbortError") showToast("We couldn't share this quote.", "error");
  }
});

document.getElementById("theme-toggle").addEventListener("click", () => {
  const nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = nextTheme;
  localStorage.setItem("quoteflow-theme", nextTheme);
  document.getElementById("theme-toggle").setAttribute(
    "aria-label",
    `Switch to ${nextTheme === "dark" ? "light" : "dark"} mode`,
  );
});

historySearch.addEventListener("input", renderHistory);
generateButton.addEventListener("click", generateQuote);

const savedTheme = localStorage.getItem("quoteflow-theme");
if (savedTheme === "dark" || savedTheme === "light") {
  document.documentElement.dataset.theme = savedTheme;
}
document.getElementById("theme-toggle").setAttribute(
  "aria-label",
  `Switch to ${document.documentElement.dataset.theme === "dark" ? "light" : "dark"} mode`,
);
if (githubPagesNeedsApi) {
  renderHistory();
  showToast("Deploy the Flask backend and set its URL in static/js/config.js.", "error");
} else {
  Promise.all([loadHistory(), loadStats()]);
}
