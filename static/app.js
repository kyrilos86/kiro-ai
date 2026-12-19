"use strict";
const $ = id => document.getElementById(id);
const state = { user: null, channels: [], config: {}, adminChannelId: null };

/* ---------- helpers ---------- */
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
let toastTimer;
function toast(msg, ok = false) {
  const t = $("toast");
  t.textContent = msg; t.className = "toast" + (ok ? " ok" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.add("hidden"), 4500);
}
function errorText(data) {
  if (!data) return "Request failed";
  if (typeof data.detail === "string") return data.detail;
  if (Array.isArray(data.detail)) return "Please check the values you entered.";
  return "Request failed";
}
async function api(url, options = {}) {
  const res = await fetch(url, { credentials: "same-origin", headers: { "Content-Type": "application/json" }, ...options });
  let data = null;
  try { data = await res.json(); } catch (_) { /* empty body */ }
  if (res.status === 401 && !url.startsWith("/api/auth/")) { showAuth(); throw new Error("Please sign in again."); }
  if (!res.ok) throw new Error(errorText(data));
  return data;
}
const post = (url, body) => api(url, { method: "POST", body: JSON.stringify(body ?? {}) });
const patch = (url, body) => api(url, { method: "PATCH", body: JSON.stringify(body) });
const del = url => api(url, { method: "DELETE" });
const guard = fn => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message); } };

/* ---------- auth ---------- */
function showAuth() {
  state.user = null;
  $("appView").classList.add("hidden"); $("authView").classList.remove("hidden");
  $("demoBox").classList.toggle("hidden", !state.config.enable_demo);
  $("signupForm").classList.toggle("hidden", !state.config.allow_signup);
  $("aiModeAuth").textContent = state.config.ai_mode === "claude"
    ? "AI engine: Claude (live)" : "AI engine: demo mode (answers come from saved memory, no model call)";
}
async function enterApp(user) {
  state.user = user;
  $("authView").classList.add("hidden"); $("appView").classList.remove("hidden");
  $("userName").textContent = user.name; $("userRole").textContent = user.role + (user.is_demo ? " · demo" : "");
  const initial = (user.name || "K").trim()[0].toUpperCase();
  $("userAvatar").textContent = initial; $("userAvatar2").textContent = initial;
  $("adminNav").classList.toggle("hidden", user.role !== "admin");
  await loadChannels();
  showPage("overview");
}
$("loginForm").addEventListener("submit", async e => {
  e.preventDefault(); $("authError").textContent = "";
  try { await enterApp(await post("/api/auth/login", { email: $("loginEmail").value, password: $("loginPassword").value })); $("loginPassword").value = ""; }
  catch (err) { $("authError").textContent = err.message; }
});
$("signupForm").addEventListener("submit", async e => {
  e.preventDefault(); $("authError").textContent = "";
  try { await enterApp(await post("/api/auth/signup", { name: $("signupName").value, email: $("signupEmail").value, password: $("signupPassword").value })); }
  catch (err) { $("authError").textContent = err.message; }
});

/* ---------- navigation ---------- */
const TITLES = {
  overview: ["Workspace overview", "Your team's work, context, and priorities in one place."],
  assistant: ["AI Assistant", "A context-aware assistant for your team."],
  tasks: ["Tasks & tracking", "Turn plans into clear ownership and action."],
  memory: ["Channel memory", "Durable context, scoped to each channel."],
  reports: ["Weekly reports", "Turn conversations into a useful team brief."],
  admin: ["Administration", "Channels, members, users and Slack linking."],
};
function showPage(name) {
  document.querySelectorAll(".page").forEach(p => p.classList.add("hidden"));
  $(name).classList.remove("hidden");
  document.querySelectorAll(".nav").forEach(b => b.classList.toggle("active", b.dataset.page === name));
  $("pageTitle").textContent = TITLES[name][0]; $("pageSub").textContent = TITLES[name][1]; $("crumb").textContent = name.toUpperCase();
  const loaders = { overview: loadOverview, assistant: loadChat, tasks: loadTasks, memory: loadMemories, admin: loadAdmin };
  if (loaders[name]) guard(loaders[name])();
}

/* ---------- channels ---------- */
async function loadChannels() {
  state.channels = await api("/api/channels");
  for (const id of ["chatChannel", "taskChannel", "memChannel", "reportChannel"]) {
    const sel = $(id), prev = sel.value;
    sel.innerHTML = state.channels.map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
    if (prev && state.channels.some(c => String(c.id) === prev)) sel.value = prev;
  }
}
const chanName = id => (state.channels.find(c => String(c.id) === String(id)) || {}).name || "";

/* ---------- overview ---------- */
async function loadOverview() {
  const d = await api("/api/overview");
  $("openTasks").textContent = d.open_tasks; $("overdue").textContent = d.overdue;
  $("memories").textContent = d.memories; $("messages").textContent = d.messages;
  const live = d.ai_mode === "claude";
  $("aiModeHeader").textContent = live ? "Claude live" : "Demo mode";
  $("statusAi").textContent = live ? "Claude is connected and answering." : "Demo mode: answers come from saved memory. No AI model is called.";
  $("statusSlack").textContent = d.slack_enabled ? "Connected: @mention KIRO in a linked Slack channel." : "Not configured on this deployment.";
  $("statusChannels").textContent = `${d.channels} channel${d.channels === 1 ? "" : "s"} you can access`;
  const tasks = await api("/api/tasks");
  const active = tasks.filter(t => t.status !== "Done").slice(0, 5);
  $("priorityTasks").innerHTML = active.length ? active.map(taskRowHtml(false)).join("") : '<div class="empty">No open tasks yet.</div>';
}

/* ---------- tasks ---------- */
const overdue = t => t.due_date && t.status !== "Done" && t.due_date < new Date().toISOString().slice(0, 10);
const taskRowHtml = editable => t => `<div class="task-row"><div class="task-main"><span class="pill task-chan">${esc(t.channel)}</span>${esc(t.title)}<small>${esc(t.owner)} · <span class="${overdue(t) ? "overdue-flag" : ""}">${esc(t.due_date || "No due date")}${overdue(t) ? " (overdue)" : ""}</span></small></div>${
  editable
    ? `<select data-change="status" data-id="${t.id}" aria-label="Status">${["In progress", "Blocked", "Done"].map(s => `<option ${t.status === s ? "selected" : ""}>${s}</option>`).join("")}</select><button class="delete" data-action="delete-task" data-id="${t.id}">Delete</button>`
    : `<span class="pill gray">${esc(t.status)}</span>`}</div>`;
async function loadTasks() {
  const tasks = await api("/api/tasks");
  $("taskList").innerHTML = tasks.length ? tasks.map(taskRowHtml(true)).join("") : '<div class="empty">No tasks yet. Add one above.</div>';
}
$("taskForm").addEventListener("submit", guard(async e => {
  e.preventDefault();
  await post(`/api/channels/${$("taskChannel").value}/tasks`, { title: $("taskTitle").value, owner: $("taskOwner").value || "Unassigned", due_date: $("taskDue").value || null });
  const ch = $("taskChannel").value; e.target.reset(); $("taskChannel").value = ch; await loadTasks();
}));

/* ---------- memory ---------- */
async function loadMemories() {
  const cid = $("memChannel").value;
  if (!cid) { $("memoryList").innerHTML = '<div class="empty">You are not a member of any channel yet. Ask an admin to add you.</div>'; return; }
  const rows = await api(`/api/channels/${cid}/memories`);
  $("memoryList").innerHTML = rows.length
    ? rows.map(m => `<div class="memory-row"><span class="channel-pill">${esc(chanName(cid))}</span><div class="fact">${esc(m.fact)}</div><button class="delete" data-action="delete-memory" data-id="${m.id}">Delete</button></div>`).join("")
    : '<div class="empty">No saved memories in this channel yet.</div>';
}
$("memChannel").addEventListener("change", guard(loadMemories));
$("memoryForm").addEventListener("submit", guard(async e => {
  e.preventDefault();
  await post(`/api/channels/${$("memChannel").value}/memories`, { fact: $("memoryFact").value });
  $("memoryFact").value = ""; await loadMemories();
}));

/* ---------- chat ---------- */
function addBubble(role, text, meta = {}) {
  const d = document.createElement("div"); d.className = "bubble " + (role === "bot" ? "bot" : "user");
  const b = document.createElement("b"); b.textContent = role === "bot" ? "KIRO" : (meta.author || "YOU").toUpperCase();
  if (meta.source === "slack") { const v = document.createElement("span"); v.className = "via"; v.textContent = "via Slack"; b.append(v); }
  const p = document.createElement("p"); p.textContent = text;
  d.append(b, p); $("chatLog").append(d); $("chatLog").scrollTop = $("chatLog").scrollHeight;
}
async function loadChat() {
  $("chatLog").innerHTML = "";
  const cid = $("chatChannel").value;
  if (!cid) { addBubble("bot", "You are not a member of any channel yet. Ask an admin to add you."); return; }
  const rows = await api(`/api/channels/${cid}/messages`);
  addBubble("bot", `Hi! I'm your team operations assistant for ${chanName(cid)}. I answer using this channel's saved memory.`);
  rows.forEach(m => addBubble(m.role === "assistant" ? "bot" : "user", m.content, { author: m.author, source: m.source }));
  const live = state.config.ai_mode === "claude"; $("modeLabel").textContent = live ? "CLAUDE LIVE" : "DEMO MODE";
}
$("chatChannel").addEventListener("change", guard(loadChat));
$("chatForm").addEventListener("submit", async e => {
  e.preventDefault();
  const msg = $("chatInput").value.trim(); if (!msg) return;
  $("chatInput").value = ""; $("chatSend").disabled = true;
  addBubble("user", msg, { author: state.user.name });
  try {
    const r = await post(`/api/channels/${$("chatChannel").value}/chat`, { message: msg });
    $("modeLabel").textContent = r.mode === "claude" ? "CLAUDE LIVE" : "DEMO MODE";
    addBubble("bot", r.answer);
  } catch (err) { addBubble("bot", "Error: " + err.message); }
  finally { $("chatSend").disabled = false; $("chatInput").focus(); }
});

/* ---------- reports ---------- */
$("makeReport").addEventListener("click", async () => {
  const cid = $("reportChannel").value; if (!cid) return;
  $("reportOutput").textContent = "Generating...";
  try { $("reportOutput").textContent = (await post(`/api/channels/${cid}/summary`)).summary; }
  catch (err) { $("reportOutput").textContent = "Error: " + err.message; }
});

/* ---------- admin ---------- */
async function loadAdmin() {
  await loadChannels();
  $("adminChannels").innerHTML = state.channels.map(c => `<div class="list-row"><div class="grow"><b>${esc(c.name)}</b><small>${c.member_count} member${c.member_count === 1 ? "" : "s"}</small></div>
    <input class="row-input" data-slack-input="${c.id}" value="${esc(c.slack_channel_id || "")}" placeholder="Slack ID (C0123…)" aria-label="Slack channel ID for ${esc(c.name)}">
    <button class="small-btn" data-action="save-slack" data-id="${c.id}">Link</button>
    <button class="small-btn" data-action="members" data-id="${c.id}">Members</button>
    <button class="delete" data-action="delete-channel" data-id="${c.id}">Delete</button></div>`).join("");
  const users = await api("/api/users");
  $("userList").innerHTML = users.map(u => `<div class="list-row"><div class="grow">${esc(u.name)}<small>${esc(u.email)}</small></div><span class="pill ${u.role === "admin" ? "" : "gray"}">${esc(u.role)}</span></div>`).join("");
  if (state.adminChannelId) await loadMembers(state.adminChannelId);
}
async function loadMembers(cid) {
  state.adminChannelId = cid;
  $("membersTitle").textContent = "Members of " + chanName(cid);
  $("memberForm").classList.remove("hidden");
  const rows = await api(`/api/channels/${cid}/members`);
  $("memberList").innerHTML = rows.length ? rows.map(u => `<div class="list-row"><div class="grow">${esc(u.name)}<small>${esc(u.email)}</small></div><button class="delete" data-action="remove-member" data-id="${u.id}">Remove</button></div>`).join("") : '<div class="empty">No explicit members. Admins always have access.</div>';
}
$("channelForm").addEventListener("submit", guard(async e => { e.preventDefault(); await post("/api/channels", { name: $("newChannel").value }); $("newChannel").value = ""; await loadAdmin(); toast("Channel created", true); }));
$("memberForm").addEventListener("submit", guard(async e => { e.preventDefault(); await post(`/api/channels/${state.adminChannelId}/members`, { email: $("memberEmail").value }); $("memberEmail").value = ""; await loadAdmin(); toast("Member added", true); }));
$("userForm").addEventListener("submit", guard(async e => { e.preventDefault(); await post("/api/users", { name: $("uName").value, email: $("uEmail").value, password: $("uPass").value, role: $("uRole").value }); e.target.reset(); await loadAdmin(); toast("User created", true); }));

/* ---------- delegated events (the CSP forbids inline handlers) ---------- */
document.addEventListener("click", guard(async e => {
  const nav = e.target.closest(".nav"); if (nav) return showPage(nav.dataset.page);
  const link = e.target.closest("[data-page-link]"); if (link) return showPage(link.dataset.pageLink);
  const el = e.target.closest("[data-action]"); if (!el) return;
  const id = el.dataset.id;
  switch (el.dataset.action) {
    case "demo": { try { await enterApp(await post("/api/auth/demo", { role: el.dataset.role })); } catch (err) { $("authError").textContent = err.message; } break; }
    case "logout": await post("/api/auth/logout"); showAuth(); break;
    case "delete-task": if (confirm("Delete this task?")) { await del(`/api/tasks/${id}`); await loadTasks(); } break;
    case "delete-memory": if (confirm("Delete this channel memory?")) { await del(`/api/channels/${$("memChannel").value}/memories/${id}`); await loadMemories(); } break;
    case "save-slack": { const v = document.querySelector(`[data-slack-input="${id}"]`).value; await patch(`/api/channels/${id}`, { slack_channel_id: v }); toast(v ? "Slack channel linked" : "Slack link removed", true); await loadAdmin(); break; }
    case "members": await loadMembers(id); break;
    case "remove-member": await del(`/api/channels/${state.adminChannelId}/members/${id}`); await loadAdmin(); break;
    case "delete-channel": if (confirm("Delete this channel and ALL of its memories, tasks and messages?")) { await del(`/api/channels/${id}`); if (String(state.adminChannelId) === id) { state.adminChannelId = null; $("memberForm").classList.add("hidden"); $("memberList").innerHTML = ""; } await loadAdmin(); } break;
  }
}));
document.addEventListener("change", guard(async e => {
  const el = e.target.closest('[data-change="status"]'); if (!el) return;
  await patch(`/api/tasks/${el.dataset.id}`, { status: el.value }); await loadTasks();
}));

/* ---------- boot ---------- */
(async function boot() {
  try { state.config = await api("/api/config"); } catch (_) { state.config = {}; }
  try { await enterApp(await api("/api/auth/me")); } catch (_) { showAuth(); }
})();
