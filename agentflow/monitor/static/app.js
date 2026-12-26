// Connects to monitor.py, keeps the selection, and draws header, lanes, feed and tabs.
import { $, el, span } from "./dom.js";
import { END, ROLES, role, tone, who } from "./labels.js";
import { PANELS } from "./panels.js";
import { apply, fresh, liveStep, nowTs } from "./state.js";

let S = null;                          // state of the run on screen
let current = null, source = null;     // its id and event stream
let tab = PANELS[0].id, picked = null; // what the user selected
let dirty = false, shownFeed = null, shownPanel = null;
let diff = { key: null, text: null };

function mark() { if (!dirty) { dirty = true; requestAnimationFrame(render); } }

// ---------------------------------------------------------------- drawing

function render() {
  dirty = false;
  if (!S || !S.run) return;
  $("sheet").hidden = $("main").hidden = false;
  const live = liveStep(S);
  renderHeader(live);
  renderLanes(live);
  renderFeed();
  renderPanel();
}

function renderHeader(live) {
  let title, cls = "";
  if (S.finish) [title, cls] = END[S.finish.status] || [S.finish.status, "bad"];
  else if (!S.alive) [title, cls] = ["Orchestrator đã ngừng chạy", "bad"];
  else if (live) title = live.role === "gate" ? "Đang chạy test" : `${live.agent} đang ${role(live.role).doing}`;
  else title = "Đang chuyển bước";
  const round = S.finish ? S.finish.rounds : (S.steps.at(-1)?.round ?? 0);
  if (round) title += S.finish ? ` sau ${round} vòng` : `, vòng ${round}/${S.run.max_rounds}`;
  if ($("status").textContent !== title) $("status").textContent = title;
  $("status").className = cls;
  document.title = title;
  $("goal").textContent = S.run.goal;

  const text = notice();
  $("notice").hidden = !text;
  $("notice").textContent = text;
  $("notice").style.borderColor = S.finish?.status === "APPROVED" ? "var(--good)" : "";
}

function notice() {
  if (!S.online) return "Mất kết nối tới monitor.py. Đang tự kết nối lại; nếu không được, hãy chạy lại python monitor.py.";
  if (S.finish?.status === "APPROVED") {
    const files = S.finish.config_changes ?? [];
    return `Kết quả ở branch ${S.run.branch}, chưa merge. Hãy đọc tab Code đã đổi trước khi merge.`
      + (files.length ? `\nXem kỹ các file có thể ảnh hưởng tới test: ${files.join(", ")}.` : "");
  }
  if (S.finish?.kept === false) return `${S.finish.detail}\nChưa gọi agent nào.`;
  if (S.finish) return `${S.finish.detail || ""}\nCode đã commit vẫn còn ở branch ${S.run.branch}.`.trim();
  if (!S.alive) return `Không còn nhận tín hiệu từ agentflow.py: terminal đã đóng hoặc máy vừa ngủ. Code đã commit vẫn còn ở branch ${S.run.branch}.`;
  return "";
}

function renderLanes(live) {
  const from = S.run.ts, total = Math.max(nowTs(S) - from, 1), box = $("lanes");
  if (!box.childElementCount) {
    for (const { id, label } of ROLES) {
      const lane = el("div", "lane " + tone(id, S.run.agents[id])), name = el("div", "label");
      lane.dataset.role = id;
      name.append(el("b", "", label), el("span", "", id === "gate" ? "máy tự chạy" : S.run.agents[id]));
      const chosen = S.run.roles?.[id];  // runs from before this was logged have none
      if (chosen) name.title = who(chosen) + (chosen.note ? `. ${chosen.note}` : "");
      lane.append(name, el("div", "track"));
      box.append(lane);
    }
  }
  const selected = picked ?? S.steps.at(-1)?.id;
  for (const s of S.steps) {
    let bar = $("bar-" + s.id);
    if (!bar) {
      bar = el("button");
      bar.id = "bar-" + s.id;
      bar.addEventListener("click", () => { picked = s.id; render(); });
      box.querySelector(`[data-role="${s.role}"] .track`).append(bar);
    }
    const end = s.to ?? nowTs(S);
    bar.className = "bar " + s.state + (s === live ? " live" : "");
    bar.style.left = `min(${(s.from - from) / total * 100}%, 100% - 7px)`;
    bar.style.width = (end - s.from) / total * 100 + "%";
    bar.setAttribute("aria-pressed", s.id === selected);
    const result = s === live ? "đang chạy" : s.state || "xong";
    bar.title = `${role(s.role).label}, vòng ${s.round}, ${span(end - s.from)}, ${result}`;
    bar.setAttribute("aria-label", bar.title);
  }
  for (const lane of box.children) lane.classList.toggle("now", lane.dataset.role === live?.role);
  $("t0").textContent = "0:00";
  $("t1").textContent = span(total);
  $("clock").textContent = "Thời gian chạy " + span(total);
}

function renderFeed() {
  const step = S.byId.get(picked) || S.steps.at(-1);
  if (!step) return;
  const box = $("feedbox"), feed = $("feed"), head = $("who");
  if (shownFeed?.id !== step.id) { feed.replaceChildren(); shownFeed = { id: step.id, n: 0 }; box.scrollTop = 0; }
  const { label } = role(step.role);
  head.className = feed.className = tone(step.role, step.agent);
  head.textContent = (step.role === "gate" ? label : `${who(step)}: ${label.toLowerCase()}`) + (step.round ? `, vòng ${step.round}` : ", trước vòng 1");
  $("follow").textContent = S.finish ? "Xem bước cuối" : "Xem bước đang chạy";
  $("follow").hidden = picked == null || picked === S.steps.at(-1).id;
  const bottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  for (; shownFeed.n < step.items.length; shownFeed.n++) {
    const [kind, text] = step.items[shownFeed.n], li = el("li", kind);
    if (kind === "tool") {
      const i = text.indexOf("  ");
      li.append(el("b", "", i < 0 ? text : text.slice(0, i)), i < 0 ? "" : text.slice(i + 2));
    } else li.textContent = text;
    feed.append(li);
  }
  if (!step.items.length && !feed.childElementCount) feed.append(el("li", "note waiting", "Đang chờ hành động đầu tiên."));
  else if (step.items.length) feed.querySelector(".waiting")?.remove();
  if (bottom) box.scrollTop = box.scrollHeight;
}

function renderPanel() {
  for (const b of $("tabs").children) {
    const on = b.dataset.tab === tab;
    b.setAttribute("aria-selected", on);
    b.tabIndex = on ? 0 : -1;
  }
  $("panel").setAttribute("aria-labelledby", "tab-" + tab);
  if (tab === "diff") loadDiff();
  // Redraw only when something a panel shows has changed, so reading is not interrupted.
  const key = [tab, S.plan ? 1 : 0, S.gate?.ts, S.review?.ts, tab === "diff" ? diff.text?.length + ":" + diff.key : ""].join("|");
  if (key === shownPanel) return;
  const sameTab = shownPanel?.split("|")[0] === tab, top = $("panel").scrollTop;
  shownPanel = key;
  $("panel").replaceChildren(...PANELS.find((p) => p.id === tab).draw(S, diff.text));
  $("panel").scrollTop = sameTab ? top : 0;
}

// ---------------------------------------------------------------- data

async function loadDiff() {
  const key = current + ":" + S.commits;
  if (!S.commits || diff.key === key) return;
  diff = { key, text: diff.key?.startsWith(current + ":") ? diff.text : null };
  let text;
  try {
    const r = await fetch(`/api/runs/${encodeURIComponent(current)}/diff`);
    text = await r.text();
    if (!r.ok) text = "Không đọc được diff: " + text;
  } catch { text = "Không đọc được diff vì mất kết nối."; }
  if (diff.key === key) { diff.text = text; shownPanel = null; mark(); }
}

function open(id) {
  source?.close();
  current = id; S = fresh(); picked = null; shownFeed = shownPanel = null; diff = { key: null, text: null };
  $("lanes").replaceChildren(); $("feed").replaceChildren();
  const mine = S;
  source = new EventSource(`/api/runs/${encodeURIComponent(id)}/events`);
  source.onmessage = (m) => { if (S === mine) { apply(S, JSON.parse(m.data)); mark(); } };
  source.addEventListener("alive", (m) => { mine.alive = m.data === "1"; mine.online = true; mark(); });
  source.onerror = () => { mine.online = false; mark(); };
}

let known = "", newest = null;
async function refreshRuns() {
  let data;
  try { data = await (await fetch("/api/runs")).json(); } catch { if (!S) $("status").textContent = "Không kết nối được monitor.py"; return; }
  const { runs, root } = data;
  if (!runs.length) {
    $("status").textContent = "Chưa có lần chạy nào"; $("runs").hidden = true;
    $("goal").textContent = `Mở terminal khác và chạy python demo.py để xem thử. Lần chạy mới sẽ tự hiện ở đây.\nThư mục đang theo dõi: ${root}`;
    return;
  }
  const key = JSON.stringify(runs.map((r) => [r.id, r.alive]));
  // Jump to a newly started run, unless you are still watching another live one.
  const top = runs[0].id, watching = S && !S.finish && S.alive;
  if (top !== newest) { newest = top; if (!current || !watching) open(top); }
  if (key !== known) {
    known = key; $("runs").hidden = false;
    $("runs").replaceChildren(...runs.map((r) => { const o = el("option", "", r.id + (r.alive ? " (đang chạy)" : "")); o.value = r.id; return o; }));
  }
  $("runs").value = current;
}

// ---------------------------------------------------------------- controls

function selectTab(id) { tab = id; mark(); }

for (const { id, label } of PANELS) {
  const b = el("button", "", label);
  b.id = "tab-" + id; b.dataset.tab = id;
  b.setAttribute("role", "tab"); b.setAttribute("aria-controls", "panel");
  b.addEventListener("click", () => selectTab(id));
  $("tabs").append(b);
}
$("tabs").addEventListener("keydown", (e) => {
  const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
  if (!step) return;
  const next = PANELS[(PANELS.findIndex((p) => p.id === tab) + step + PANELS.length) % PANELS.length].id;
  selectTab(next);
  $("tab-" + next).focus();
});
$("runs").addEventListener("change", (e) => open(e.target.value));
$("follow").addEventListener("click", () => { picked = null; mark(); });

refreshRuns();
setInterval(refreshRuns, 3000);
setInterval(() => { if (S?.run && !S.finish && S.alive) mark(); }, 1000);
