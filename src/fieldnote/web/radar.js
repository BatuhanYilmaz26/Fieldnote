// News radar: ranked, unverified stories the author can turn into a draft.
// All remote text is inserted as text nodes; links pass through safeExternalUrl.
export function createRadarController({ api, showError, announce, safeExternalUrl, onDraft }) {
  const $ = (id) => document.getElementById(id);
  const NOTIFY_KEY = "fieldnote.radar.notify";
  const CHANNELS = { official: "Official", research: "Research", news: "News", community: "Community", social: "X and LinkedIn", code: "Releases", fixture: "Synthetic" };
  let data = null;
  let loading = false;
  let timer = null;
  let visible = false;
  let known = null;
  let fresh = new Set(); // New at the start of this visit; labels stay until the next one.

  function ago(value) {
    const minutes = Math.max(0, Math.round((Date.now() - new Date(value).getTime()) / 60000));
    if (!Number.isFinite(minutes)) return "date unknown";
    if (minutes < 1) return "just now";
    if (minutes < 60) return `${minutes} min ago`;
    if (minutes < 2160) return `${Math.round(minutes / 60)} h ago`;
    return `${Math.round(minutes / 1440)} days ago`;
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function externalLink(url, text) {
    const href = safeExternalUrl(url);
    if (!href) return element("span", "", text);
    const link = element("a", "", text);
    link.href = href; link.target = "_blank"; link.rel = "noopener noreferrer";
    return link;
  }

  function button(text, action, className = "secondary") {
    const node = element("button", className, text);
    node.type = "button";
    node.addEventListener("click", action);
    return node;
  }

  const isNew = (story) => story.is_new || fresh.has(story.id);

  function wanted(story) {
    const filter = $("radar-filter").value;
    if (filter === "saved") return story.saved;
    if (filter === "new") return isNew(story);
    if (filter === "all") return true;
    return story.coverage.some((item) => item.channel === filter);
  }

  async function choose(story, choice, message) {
    try {
      await api(`/api/v1/radar/stories/${story.id}/choice`, { method: "POST", body: { choice } });
      announce(message);
      await load();
      const next = $("radar-list").querySelector("h2 a");
      (choice === "dismissed" && next ? next : $("radar-title")).focus();
    } catch (error) { showError(error); }
  }

  function storyRow(story) {
    const row = element("li", "radar-story");
    const heading = element("h2");
    heading.append(externalLink(story.url, story.title));
    const facts = [story.publisher, story.published_at ? ago(story.published_at) : `found ${ago(story.first_seen_at)}, date unknown`];
    if (isNew(story)) facts.push("New since your last visit");
    if (story.already_drafted) facts.push("Already in one of your drafts");
    const meta = element("p", "radar-meta", facts.join(" · "));
    row.append(heading, meta);
    if (story.summary && story.summary !== story.title) row.append(element("p", "radar-summary", story.summary));
    row.append(element("p", "radar-why", `Why it ranks here: ${story.reasons.join(". ")}.`));
    if (story.coverage.length > 1 || story.coverage[0].discussion_url) {
      const details = element("details");
      details.append(element("summary", "", story.coverage.length > 1 ? (story.mentions > story.coverage.length ? `First ${story.coverage.length} of ${story.mentions} mentions` : `All ${story.mentions} mentions`) : "Discussion"));
      const list = element("ul", "radar-coverage");
      for (const item of story.coverage) {
        const entry = element("li");
        entry.append(externalLink(item.url, item.title), element("span", "", ` ${item.publisher}`));
        if (item.discussion_url) entry.append(" ", externalLink(item.discussion_url, item.engagement ? `Discussion (${item.engagement.toLocaleString()} points)` : "Discussion"));
        list.append(entry);
      }
      details.append(list); row.append(details);
    }
    const actions = element("div", "actions");
    const label = (node, text) => { node.setAttribute("aria-label", `${text}: ${story.title}`); return node; };
    actions.append(
      label(button("Write a post", () => onDraft(story, "social")), "Write a post"),
      label(button("Write an article", () => onDraft(story, "article")), "Write an article"),
      label(button(story.saved ? "Remove from saved" : "Save", () => choose(story, story.saved ? null : "saved", story.saved ? "Story removed from saved." : "Story saved."), "text-button"), story.saved ? "Remove from saved" : "Save"),
      label(button("Not for me", () => choose(story, "dismissed", "Story hidden."), "text-button"), "Hide"),
    );
    row.append(actions);
    return row;
  }

  function render() {
    if (!data) return;
    const stories = data.stories.filter(wanted);
    $("radar-list").replaceChildren(...stories.map(storyRow));
    const status = [];
    if (data.mode === "off") status.push("The news radar is turned off. Set NEWS_RADAR=live, or LIVE_MODE=true, and restart.");
    else if (data.mode === "fixture") status.push("Synthetic stories for a local demonstration. Set LIVE_MODE=true to collect real news.");
    else {
      status.push(data.updated_at ? `Updated ${ago(data.updated_at)}.` : "Waiting for the first check.");
      if (data.pending) status.push(`Checking ${data.pending} source${data.pending === 1 ? "" : "s"} now.`);
      status.push(`${data.sources.working} of ${data.sources.total} sources working.`);
      if (!data.search_enabled) status.push("X, LinkedIn and news search need a TinyFish key.");
      if (!data.worker_online) status.push("The background worker is offline, so nothing new is being collected.");
    }
    if (!stories.length && data.mode !== "off") status.push(data.stories.length ? "No stories match this filter." : "No stories in this period yet.");
    $("radar-status").textContent = status.join(" ");
    $("radar-failing").hidden = !data.sources.failing.length;
    $("radar-failing-list").replaceChildren(...data.sources.failing.map((item) => element("li", "", `${item.publisher}: ${String(item.code || "failed").replaceAll("_", " ")}`)));
  }

  function badge() {
    const count = data ? data.new_notable : 0;
    $("radar-count").textContent = String(count);
    $("radar-count").hidden = !count;
    $("nav-radar").setAttribute("aria-label", count ? `News radar, ${count} new big ${count === 1 ? "story" : "stories"}` : "News radar");
  }

  function notify() {
    const notable = data.stories.filter((story) => story.notable && story.is_new);
    const arrived = known ? notable.filter((story) => !known.has(story.id)) : [];
    known = new Set([...(known || []), ...notable.map((story) => story.id)]);
    if (!arrived.length || !$("radar-notify").checked || !("Notification" in window) || Notification.permission !== "granted") return;
    const note = new Notification(arrived.length === 1 ? arrived[0].title : `${arrived.length} big AI stories`, {
      body: arrived.length === 1 ? arrived[0].reasons.slice(0, 2).join(". ") : arrived.slice(0, 3).map((story) => story.title).join("\n"), tag: "fieldnote-radar",
    });
    note.addEventListener("click", () => { window.focus(); $("nav-radar").click(); note.close(); });
  }

  async function load() {
    if (loading) return;
    loading = true;
    try {
      data = await api(`/api/v1/radar?days=${$("radar-window").value}`);
      render(); badge(); notify();
    } catch (error) {
      if (visible) { $("radar-status").textContent = "The radar could not be loaded. Your drafts are not affected."; showError(error); }
    } finally { loading = false; schedule(); }
  }

  function schedule() {
    window.clearTimeout(timer);
    // Poll quickly only while a requested check is still running on screen.
    timer = window.setTimeout(load, visible && data?.pending && data.worker_online ? 4000 : 120000);
  }

  async function refresh() {
    const control = $("radar-refresh");
    control.disabled = true;
    try {
      const result = await api("/api/v1/radar/refresh", { method: "POST" });
      announce(result.requested ? "Checking sources. New stories appear here as they arrive." : "Every source was checked within the last few minutes.");
      await load();
    } catch (error) { showError(error); }
    finally { control.disabled = false; }
  }

  async function open() {
    visible = true;
    await load();
    // Keep the "new" labels on screen; only the next visit starts from here.
    if (data) fresh = new Set(data.stories.filter((story) => story.is_new).map((story) => story.id));
    if (data) api("/api/v1/radar/seen", { method: "POST" }).then(() => { data.new_notable = 0; badge(); }).catch(() => {});
  }

  for (const [value, label] of Object.entries(CHANNELS)) if (value !== "fixture") $("radar-filter").append(new Option(label, value));
  $("radar-refresh").addEventListener("click", refresh);
  $("radar-window").addEventListener("change", load);
  $("radar-filter").addEventListener("change", render);
  try { $("radar-notify").checked = localStorage.getItem(NOTIFY_KEY) === "on" && "Notification" in window && Notification.permission === "granted"; } catch { /* storage unavailable */ }
  $("radar-notify").addEventListener("change", async () => {
    let enabled = $("radar-notify").checked;
    if (enabled && (!("Notification" in window) || await Notification.requestPermission() !== "granted")) {
      enabled = false;
      $("radar-notify").checked = false;
      announce("Your browser did not allow notifications. The count beside News radar still updates.");
    }
    try { localStorage.setItem(NOTIFY_KEY, enabled ? "on" : "off"); } catch { /* storage unavailable */ }
  });

  return { load, open, close: () => { visible = false; } };
}
