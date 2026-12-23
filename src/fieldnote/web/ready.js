// Ready to post: finished texts to copy, with posting steps for each platform.
// Everything shown comes from a saved revision. Nothing is posted from here.
export function createReadyController({ api, showError, announce, safeExternalUrl, onEdit }) {
  const $ = (id) => document.getElementById(id);
  const PLATFORMS = { linkedin: "LinkedIn", x: "X", medium: "Medium" };
  const REVIEW = { approved: "Checks passed", needs_review: "Check before posting", unassessed: "Edited, not reviewed", failed: "Check before posting" };
  const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  let drafts = [];
  let selected = null;
  let draft = null;
  let platform = "linkedin";
  let variant = null;
  let ticket = 0;

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function button(text, action, className = "secondary") {
    const node = element("button", className, text);
    node.type = "button";
    node.addEventListener("click", action);
    return node;
  }

  function link(url, text, className = "") {
    const href = safeExternalUrl(url);
    if (!href) return element("span", className, text);
    const node = element("a", className, text);
    node.href = href; node.target = "_blank"; node.rel = "noopener noreferrer";
    return node;
  }

  async function copy(text, said) {
    try { await navigator.clipboard.writeText(text); announce(said); $("ready-status").textContent = said; }
    catch { $("ready-status").textContent = "Your browser blocked copying. Select the text and copy it yourself."; }
  }

  async function copyStory() {
    try {
      await navigator.clipboard.write([new ClipboardItem({
        "text/html": new Blob([draft.medium_html], { type: "text/html" }), "text/plain": new Blob([draft.medium_text], { type: "text/plain" }),
      })]);
      announce("Story copied with formatting."); $("ready-status").textContent = "Story copied with formatting.";
    } catch { await copy(draft.medium_text, "Story copied as plain text."); }
  }

  // The next listed slot after now, in this computer's time zone.
  function nextSlot(slots, now = new Date()) {
    const dates = slots.map(({ day, hour }) => {
      const date = new Date(now); date.setHours(hour, 0, 0, 0);
      date.setDate(date.getDate() + ((day - date.getDay() + 7) % 7));
      if (date <= now) date.setDate(date.getDate() + 7);
      return date;
    }).sort((a, b) => a - b);
    return `${DAYS[dates[0].getDay()]} ${dates[0].toLocaleDateString(undefined, { day: "numeric", month: "long" })}, ${dates[0].toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}`;
  }

  function renderList() {
    $("ready-list").replaceChildren(...drafts.map((item) => {
      const row = element("li");
      const open = button("", () => select(item.run_id), "ready-item");
      open.append(element("strong", "", item.title));
      const posted = item.posted.map((name) => PLATFORMS[name] || name);
      open.append(element("span", "", `${item.format === "article" ? "Article and posts" : "Posts"} · ${posted.length ? `Posted on ${posted.join(", ")}` : item.synthetic ? "Sample text, do not post" : REVIEW[item.review_status] || "Check before posting"}`));
      if (item.run_id === selected) open.setAttribute("aria-current", "true");
      row.append(open);
      return row;
    }));
  }

  function renderPosts(current) {
    const box = element("div", "ready-posts");
    if (platform === "medium") {
      box.append(element("h3", "", draft.title), element("p", "ready-story", draft.medium_text), button("Copy the story", copyStory));
      return box;
    }
    current.posts.forEach((text, index) => {
      const post = element("article", "ready-post");
      const limit = platform === "x" ? 280 : 3000;
      const many = current.posts.length > 1;
      post.append(element("p", "ready-text", text));
      const foot = element("div", "ready-foot");
      foot.append(element("span", "", `${many ? `Post ${index + 1} of ${current.posts.length} · ` : ""}${current.counts[index]} of ${limit.toLocaleString()} characters`),
        button(many ? `Copy post ${index + 1}` : "Copy post", () => copy(text, many ? `Post ${index + 1} copied.` : "Post copied.")));
      post.append(foot); box.append(post);
    });
    return box;
  }

  function renderSteps(place, current) {
    const box = element("div", "ready-guide");
    if (place.timing) {
      const when = element("section", "ready-when");
      when.append(element("h3", "", "When to post"), element("p", "", place.timing.advice));
      when.append(element("p", "", `Next good slot on this computer's clock: ${nextSlot(place.timing.slots)}.`));
      const why = element("p", "ready-why", `${place.timing.text} `);
      why.append(link(place.timing.why.url, place.timing.why.title)); when.append(why);
      box.append(when);
    }
    box.append(element("h3", "", "Steps"));
    const list = element("ol", "ready-steps");
    const check = element("li");
    check.append(element("strong", "", "Check the facts"), element("p", "", "Open the sources and confirm every number and name. Change any sentence you would not say yourself."));
    const sources = element("ul", "ready-sources");
    for (const source of draft.references) { const row = element("li"); row.append(link(source.url, source.title || source.url)); sources.append(row); }
    check.append(sources); list.append(check);
    for (const step of current.steps) {
      const row = element("li");
      row.append(element("strong", "", step.title), element("p", "", step.text));
      const actions = element("div", "ready-actions");
      if (step.copy && step.copy !== current.posts[0]) {
        row.append(element("p", "ready-copy", step.copy));
        actions.append(button("Copy this text", () => copy(step.copy, "Copied.")));
      }
      if (step.open_url) actions.append(link(step.open_url, step.open_label, "button-link"));
      if (actions.children.length) row.append(actions);
      if (step.why) { const why = element("p", "ready-why", "Based on "); why.append(link(step.why.url, step.why.title)); row.append(why); }
      list.append(row);
    }
    const last = element("li");
    last.append(element("strong", "", "Save the link here"), element("p", "", "Paste the address of your post, so you can see what is already out."));
    const form = element("form", "ready-record");
    const label = element("label", "", "Address of the published post"); label.htmlFor = "ready-url";
    const input = element("input"); input.id = "ready-url"; input.type = "url"; input.required = true; input.placeholder = "https://…";
    const save = element("button", "secondary", "Save link"); save.type = "submit";
    form.append(label, input, save);
    form.addEventListener("submit", (event) => { event.preventDefault(); record(input.value.trim(), current, save); });
    last.append(form); list.append(last); box.append(list);
    return box;
  }

  async function record(url, current, control) {
    const run = selected;
    const place = platform;
    control.disabled = true;
    try {
      const body = { content_hash: draft.content_hash };
      const linkedin = draft.platforms.linkedin?.variants[0].posts[0];
      if (linkedin) body.linkedin_text = linkedin;
      const posts = place === "x" ? current.posts : draft.platforms.x?.variants[0].posts;
      if (posts) body.x_posts = posts;
      const saved = await api(`/api/v1/runs/${run}/revisions/${draft.revision_id}/packages`, { method: "POST", body });
      await api(`/api/v1/runs/${run}/packages/${saved.id}/publications`, { method: "POST", body: { platform: place, url, published_at: new Date().toISOString() } });
      drafts = (await api("/api/v1/ready")).drafts;
      renderList();
      announce("Link saved."); $("ready-status").textContent = `Saved as posted on ${PLATFORMS[place]}.`;
    } catch (error) { showError(error); }
    finally { control.disabled = false; }
  }

  function render() {
    const detail = $("ready-detail");
    if (!draft) { detail.replaceChildren(); return; }
    const names = Object.keys(PLATFORMS).filter((name) => draft.platforms[name]);
    if (!names.includes(platform)) platform = names[0];
    const place = draft.platforms[platform];
    const current = place.variants.find((item) => item.id === variant) || place.variants[0];
    variant = current.id;
    const run = selected;
    const head = element("div", "ready-head");
    const title = element("h2", "", draft.title); title.id = "ready-draft-title"; title.tabIndex = -1;
    head.append(title, element("p", draft.review_status === "approved" ? "ready-ok" : "ready-check", REVIEW[draft.review_status] || REVIEW.needs_review), button("Edit this draft", () => onEdit(run)));
    detail.replaceChildren(head);
    if (draft.synthetic) detail.append(element("p", "ready-check", "This is synthetic demonstration text. Do not post it."));
    if (draft.issues.length) {
      const more = element("details", "ready-issues");
      const summary = element("summary", "", `${draft.issues.length} ${draft.issues.length === 1 ? "point" : "points"} from the review`);
      const list = element("ul"); for (const issue of draft.issues) list.append(element("li", "", issue));
      more.append(summary, list); detail.append(more);
    }
    const tabs = element("div", "channel-switch"); tabs.setAttribute("role", "group"); tabs.setAttribute("aria-label", "Platform");
    for (const name of names) {
      const tab = button(PLATFORMS[name], () => { platform = name; variant = null; render(); $("ready-detail").querySelector("[data-platform][aria-pressed='true']").focus(); });
      tab.dataset.platform = name; tab.setAttribute("aria-pressed", String(name === platform)); tabs.append(tab);
    }
    detail.append(tabs);
    if (place.variants.length > 1) {
      const kinds = element("div", "ready-kinds"); kinds.setAttribute("role", "group"); kinds.setAttribute("aria-label", "Kind of post");
      for (const item of place.variants) {
        const kind = button(item.label, () => { variant = item.id; render(); $("ready-detail").querySelector("[data-kind][aria-pressed='true']").focus(); });
        kind.dataset.kind = item.id; kind.setAttribute("aria-pressed", String(item.id === variant)); kinds.append(kind);
      }
      detail.append(element("p", "help", place.choice), kinds);
    }
    const body = element("div", "ready-body");
    body.append(renderPosts(current), renderSteps(place, current));
    detail.append(body, element("p", "help", `Posting advice last checked on ${draft.checked}. These are averages across many accounts, not a promise of views.`));
  }

  async function select(run, focus = true) {
    const own = ++ticket;
    selected = run; variant = null; renderList();
    try {
      const value = await api(`/api/v1/runs/${run}/ready`);
      if (own !== ticket) return;
      draft = value; $("ready-status").textContent = ""; render();
      if (focus) $("ready-draft-title").focus();
    } catch (error) { if (own === ticket) { draft = null; render(); showError(error); } }
  }

  async function open() {
    try {
      const value = await api("/api/v1/ready");
      drafts = value.drafts;
      $("ready-empty").hidden = drafts.length > 0;
      $("ready-layout").hidden = drafts.length === 0;
      if (!drafts.length) return;
      if (!drafts.some((item) => item.run_id === selected)) selected = (drafts.find((item) => !item.posted.length) || drafts[0]).run_id;
      await select(selected, false);
    } catch (error) { showError(error); }
  }

  $("ready-refresh").addEventListener("click", open);
  return { open };
}
