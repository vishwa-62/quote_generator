const quoteText = document.getElementById("quote-text");
const quoteAuthor = document.getElementById("quote-author");
const quoteCard = document.getElementById("quote-card");
const generateButton = document.getElementById("generate-button");
const favoriteButton = document.getElementById("favorite-button");
const recentList = document.getElementById("recent-list");
const historyList = document.getElementById("history-list");
const favoritesList = document.getElementById("favorites-list");
const toastRegion = document.getElementById("toast-region");
const state = {
  recent: [],
  fullHistory: [],
  favourites: [],
  currentQuote: null,
  historyPage: 1,
  historyPages: 1,
  loading: false,
};
const apiBaseUrl = (window.QUOTEFLOW_API_BASE_URL || "").replace(/\/+$/, "");
const githubPagesNeedsApi = window.location.hostname.endsWith(".github.io") && !apiBaseUrl;

function apiUrl(path) {
  return apiBaseUrl ? `${apiBaseUrl}${path}` : path;
}

function errorText(error) {
  return error && typeof error.message === "string" && error.message
    ? error.message
    : "Something went wrong. Please try again.";
}

async function api(path, options = {}) {
  let response;
  try {
    response = await fetch(apiUrl(path), {
      ...options,
      headers: { Accept: "application/json", ...options.headers },
      cache: path === "/api/quote" ? "no-store" : options.cache,
    });
  } catch {
    throw new Error("We couldn't connect to QuoteFlow. Check your connection and try again.");
  }

  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error("The server returned an unexpected response. Please try again.");
  }
  if (!response.ok || payload.success !== true) {
    const error = new Error(
      payload.error?.message || "Something went wrong. Please try again.",
    );
    error.payload = payload;
    error.status = response.status;
    throw error;
  }
  return payload;
}

function showToast(message, type = "success") {
  const toast = document.createElement("div");
  toast.className = `toast${type === "error" ? " error" : ""}`;
  toast.textContent = message;
  toastRegion.appendChild(toast);
  window.setTimeout(() => toast.remove(), 3600);
}

function formatDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Date unavailable";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function showQuote(quote) {
  if (!quote || typeof quote.text !== "string" || typeof quote.author !== "string") {
    return;
  }
  state.currentQuote = quote;
  quoteText.textContent = quote.text;
  quoteAuthor.textContent = `— ${quote.author}`;
  favoriteButton.disabled = !Number.isInteger(quote.id);
  favoriteButton.classList.toggle("is-favourite", Boolean(quote.is_favourite));
  favoriteButton.setAttribute(
    "aria-label",
    quote.is_favourite ? "Remove quote from favourites" : "Add quote to favourites",
  );
  favoriteButton.title = quote.is_favourite ? "Remove from favourites" : "Add to favourites";
  quoteCard.classList.remove("is-changing");
  void quoteCard.offsetWidth;
  quoteCard.classList.add("is-changing");
}

function createEmptyState(title, message, icon = "✧") {
  const empty = document.createElement("div");
  empty.className = "empty-state";
  const mark = document.createElement("span");
  mark.className = "empty-icon";
  mark.setAttribute("aria-hidden", "true");
  mark.textContent = icon;
  const heading = document.createElement("strong");
  heading.textContent = title;
  const caption = document.createElement("span");
  caption.textContent = message;
  empty.append(mark, heading, caption);
  return empty;
}

function quoteMatchesSearch(item, inputId) {
  const input = document.getElementById(inputId);
  const query = input ? input.value.trim().toLocaleLowerCase() : "";
  return `${item.text} ${item.author}`.toLocaleLowerCase().includes(query);
}

function showHistory(items, container, searchId, emptyTitle, emptyMessage) {
  const search = document.getElementById(searchId);
  const query = search ? search.value.trim() : "";
  const matches = items.filter((item) => quoteMatchesSearch(item, searchId));
  container.replaceChildren();
  if (!matches.length) {
    const searched = Boolean(query);
    container.append(
      createEmptyState(
        searched ? "No matching quotes" : emptyTitle,
        searched ? "Try a different word or author to search your collection." : emptyMessage,
        searched ? "⌕" : "✧",
      ),
    );
    return;
  }

  matches.forEach((item, index) => {
    const card = document.createElement("article");
    card.className = "quote-tile";
    card.style.animationDelay = `${Math.min(index, 8) * 30}ms`;
    const text = document.createElement("p");
    text.className = "tile-quote";
    text.textContent = `“${item.text}”`;
    const meta = document.createElement("div");
    meta.className = "tile-meta";
    const author = document.createElement("span");
    author.className = "tile-author";
    author.textContent = `— ${item.author}`;
    const date = document.createElement("time");
    date.className = "tile-date";
    date.dateTime = item.fetched_at || "";
    date.textContent = formatDate(item.fetched_at);
    const tools = document.createElement("span");
    tools.className = "tile-tools";
    tools.append(
      createTileAction(
        "copy",
        item.id,
        "Copy quote",
        '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"></rect><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"></path></svg>',
      ),
      createTileAction(
        "favorite",
        item.id,
        item.is_favourite ? "Remove from favourites" : "Add to favourites",
        '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.8 8.7c0 5.2-8.8 10-8.8 10s-8.8-4.8-8.8-10a4.7 4.7 0 0 1 8.8-2.3 4.7 4.7 0 0 1 8.8 2.3Z"></path></svg>',
        item.is_favourite,
      ),
    );
    meta.append(author, date, tools);
    card.append(text, meta);
    container.append(card);
  });
}

function createTileAction(action, id, label, icon, isFavourite = false) {
  const button = document.createElement("button");
  button.className = `tile-action${isFavourite ? " is-favourite" : ""}`;
  button.type = "button";
  button.dataset.action = action;
  button.dataset.quoteId = String(id);
  button.setAttribute("aria-label", label);
  button.title = label;
  button.innerHTML = icon;
  return button;
}

function renderRecent() {
  showHistory(
    state.recent,
    recentList,
    "recent-search",
    "Your collection starts here",
    "Generate a quote you love and it will be saved here.",
  );
}

function renderFullHistory() {
  showHistory(
    state.fullHistory,
    historyList,
    "history-search",
    "Nothing saved just yet",
    "Your complete quote history will appear here.",
  );
}

function renderFavourites() {
  showHistory(
    state.favourites,
    favoritesList,
    "favorites-search",
    "Make a quote your favourite",
    "Tap the heart on any saved quote to keep it close.",
    );
}

async function loadHistory() {
  try {
    const payload = await api("/api/history");
    state.recent = payload.history;
    if (!state.currentQuote && state.recent.length) {
      showQuote(state.recent[0]);
    }
    renderRecent();
  } catch (error) {
    recentList.replaceChildren();
    recentList.append(
      createEmptyState("History unavailable", errorText(error), "…"),
    );
    showToast(errorText(error), "error");
  }
}

async function loadFullHistory(page = state.historyPage) {
  const query = document.getElementById("history-search").value.trim();
  const payload = await api(
    `/api/history/all?page=${page}&per_page=10&q=${encodeURIComponent(query)}`,
  );
  state.fullHistory = payload.history;
  state.historyPage = payload.page;
  state.historyPages = Math.max(1, payload.pages);
  document.getElementById("history-page-label").textContent =
    `Page ${state.historyPage} of ${state.historyPages}`;
  document.getElementById("history-previous").disabled = state.historyPage <= 1;
  document.getElementById("history-next").disabled =
    state.historyPage >= state.historyPages;
  renderFullHistory();
}

async function loadFavourites() {
  try {
    const payload = await api("/api/favourites");
    state.favourites = payload.favourites;
    renderFavourites();
  } catch (error) {
    favoritesList.replaceChildren();
    favoritesList.append(
      createEmptyState("Favourites unavailable", errorText(error), "…"),
    );
    showToast(errorText(error), "error");
  }
}

async function loadStats() {
  try {
    const payload = await api("/api/stats");
    document.getElementById("stats-total").textContent = payload.total.toLocaleString();
    document.getElementById("stats-today").textContent = payload.today.toLocaleString();
    document.getElementById("stats-favourites").textContent =
      payload.favourites.toLocaleString();
    document.getElementById("nav-favourite-count").textContent =
      payload.favourites.toLocaleString();
    const connection = document.getElementById("connection-status");
    const label = document.getElementById("connection-label");
    connection.dataset.status = payload.api.status;
    label.textContent =
      payload.api.status === "connected"
        ? "API connected"
        : payload.api.status === "unavailable"
          ? "API unavailable"
          : "Not checked yet";
    connection.title = payload.api.checked_at
      ? `Last checked ${formatDate(payload.api.checked_at)}`
      : "Status updates after a quote request";
  } catch (error) {
    showToast(errorText(error), "error");
  }
}

async function getQuote() {
  if (state.loading) return;
  if (githubPagesNeedsApi) {
    showToast("Connect the Flask backend in static/js/config.js to generate quotes.", "error");
    return;
  }

  state.loading = true;
  generateButton.disabled = true;
  generateButton.classList.add("is-loading");
  generateButton.setAttribute("aria-busy", "true");
  quoteCard.setAttribute("aria-busy", "true");
  try {
    const payload = await api("/api/quote", { method: "GET" });
    showQuote(payload.quote);
    state.recent = payload.history;
    renderRecent();
    showToast(
      payload.duplicate
        ? "This quote is already in your collection."
        : "A new thought has been added to your collection.",
    );
    await Promise.all([loadStats(), loadFavourites()]);
  } catch (error) {
    if (error.payload && Array.isArray(error.payload.history)) {
      state.recent = error.payload.history;
      renderRecent();
    }
    showToast(errorText(error), "error");
    await loadStats();
  } finally {
    state.loading = false;
    generateButton.disabled = false;
    generateButton.classList.remove("is-loading");
    generateButton.removeAttribute("aria-busy");
    quoteCard.setAttribute("aria-busy", "false");
  }
}

function getQuoteById(id) {
  const allQuotes = [
    state.currentQuote,
    ...state.recent,
    ...state.fullHistory,
    ...state.favourites,
  ].filter(Boolean);
  return allQuotes.find((item) => String(item.id) === String(id));
}

function currentQuoteText(item = state.currentQuote) {
  return item ? `“${item.text}”\n— ${item.author}` : "";
}

async function copyText(text) {
  if (!text) {
    showToast("Generate a quote before copying it.", "error");
    return;
  }
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
    } else {
      const field = document.createElement("textarea");
      field.value = text;
      field.setAttribute("readonly", "");
      field.style.position = "fixed";
      field.style.opacity = "0";
      document.body.append(field);
      field.select();
      const copied = document.execCommand("copy");
      field.remove();
      if (!copied) throw new Error("Clipboard is unavailable");
    }
    showToast("Quote copied to your clipboard.");
  } catch {
    showToast("Clipboard access isn't available in this browser.", "error");
  }
}

async function toggleFavourite(item) {
  if (!item || !Number.isInteger(item.id)) return;
  const wasFavourite = Boolean(item.is_favourite);
  try {
    if (wasFavourite) {
      await api(`/api/favourites/${item.id}`, { method: "DELETE" });
    } else {
      await api("/api/favourites", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: item.text, author: item.author }),
      });
    }
    item.is_favourite = !wasFavourite;
    if (state.currentQuote && state.currentQuote.id === item.id) {
      state.currentQuote.is_favourite = !wasFavourite;
      favoriteButton.classList.toggle("is-favourite", !wasFavourite);
      favoriteButton.setAttribute(
        "aria-label",
        wasFavourite ? "Add quote to favourites" : "Remove quote from favourites",
      );
      favoriteButton.title = wasFavourite ? "Add to favourites" : "Remove from favourites";
    }
    showToast(wasFavourite ? "Removed from your favourites." : "Added to your favourites.");
    await Promise.all([loadFavourites(), loadStats(), loadHistory()]);
    if (state.fullHistory.length) await loadFullHistory(state.historyPage);
  } catch (error) {
    showToast(errorText(error), "error");
  }
}

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const toggle = document.getElementById("theme-toggle");
  toggle.setAttribute(
    "aria-label",
    `Switch to ${theme === "dark" ? "light" : "dark"} mode`,
  );
  try {
    localStorage.setItem("quoteflow-theme", theme);
  } catch {
    showToast("Your theme preference could not be saved on this device.", "error");
  }
}

async function switchView(viewName) {
  const target = ["discover", "history", "favorites"].includes(viewName)
    ? viewName
    : "discover";
  document.querySelectorAll(".view").forEach((view) => {
    const active = view.id === `view-${target}`;
    view.hidden = !active;
    view.classList.toggle("active-view", active);
  });
  document.querySelectorAll("[data-view]").forEach((link) => {
    link.classList.toggle("active", link.dataset.view === target);
  });
  window.history.replaceState(null, "", `#${target}`);
  window.scrollTo({ top: 0, behavior: "smooth" });
  if (target === "history") {
    try {
      await loadFullHistory(1);
    } catch (error) {
      historyList.replaceChildren();
      historyList.append(
        createEmptyState("History unavailable", errorText(error), "…"),
      );
      showToast(errorText(error), "error");
    }
  } else if (target === "favorites") {
    await loadFavourites();
  }
}

document.querySelectorAll("[data-view]").forEach((link) => {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    switchView(link.dataset.view);
  });
});
document.getElementById("theme-toggle").addEventListener("click", () => {
  const nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  setTheme(nextTheme);
});
generateButton.addEventListener("click", getQuote);
favoriteButton.addEventListener("click", () => toggleFavourite(state.currentQuote));
document.getElementById("copy-button").addEventListener("click", () =>
  copyText(currentQuoteText()),
);
document.getElementById("share-button").addEventListener("click", async () => {
  const text = currentQuoteText();
  if (!text) {
    showToast("Generate a quote before sharing it.", "error");
    return;
  }
  try {
    if (navigator.share) {
      await navigator.share({ title: "A thought from QuoteFlow", text });
    } else {
      await copyText(text);
      showToast("Sharing isn't supported here, so the quote was copied instead.");
    }
  } catch (error) {
    if (error.name !== "AbortError") {
      showToast("We couldn't share this quote.", "error");
    }
  }
});
document.getElementById("recent-search").addEventListener("input", renderRecent);
let historySearchTimer;
document.getElementById("history-search").addEventListener("input", () => {
  window.clearTimeout(historySearchTimer);
  historySearchTimer = window.setTimeout(async () => {
    try {
      await loadFullHistory(1);
    } catch (error) {
      showToast(errorText(error), "error");
    }
  }, 180);
});
document.getElementById("favorites-search").addEventListener("input", renderFavourites);
document.getElementById("history-previous").addEventListener("click", async () => {
  if (state.historyPage <= 1) return;
  try {
    await loadFullHistory(state.historyPage - 1);
  } catch (error) {
    showToast(errorText(error), "error");
  }
});
document.getElementById("history-next").addEventListener("click", async () => {
  if (state.historyPage >= state.historyPages) return;
  try {
    await loadFullHistory(state.historyPage + 1);
  } catch (error) {
    showToast(errorText(error), "error");
  }
});
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const item = getQuoteById(button.dataset.quoteId);
  if (button.dataset.action === "favorite") toggleFavourite(item);
  if (button.dataset.action === "copy") copyText(currentQuoteText(item));
});

let savedTheme = "light";
try {
  savedTheme = localStorage.getItem("quoteflow-theme") === "dark" ? "dark" : "light";
} catch {
  savedTheme = "light";
}
document.documentElement.dataset.theme = savedTheme;
document.getElementById("theme-toggle").setAttribute(
  "aria-label",
  `Switch to ${savedTheme === "dark" ? "light" : "dark"} mode`,
);
if (githubPagesNeedsApi) {
  recentList.replaceChildren(
    createEmptyState("Connect your quote service", "Set the Flask API URL in static/js/config.js to load your collection.", "↗"),
  );
  document.getElementById("connection-label").textContent = "Backend not configured";
  document.getElementById("connection-status").dataset.status = "unavailable";
} else {
  Promise.all([loadHistory(), loadStats(), loadFavourites()]);
  const initialView = window.location.hash.slice(1);
  if (initialView && initialView !== "discover") switchView(initialView);
}
