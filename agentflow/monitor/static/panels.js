// The tabs on the right. To add one, add an entry to PANELS: { id, label, draw(state, diffText) -> nodes }.
import { el, list } from "./dom.js";

const empty = (text) => [el("p", "empty", text)];

function criteria(S) {
  if (!S.plan) return empty("Tiêu chí sẽ hiện ở đây khi Claude lập xong kế hoạch.");
  const items = el("ol");
  items.id = "criteria";
  S.plan.acceptance_criteria.forEach((text, i) => {
    const c = S.review?.criteria.find((x) => x.number === i + 1);
    const li = el("li", c ? (c.met ? "met" : "unmet") : ""), body = el("div");
    body.append(el("p", "", text));
    if (c?.why) body.append(el("p", "why", c.why));
    li.append(el("span", "mark", c ? (c.met ? "Đạt" : "Chưa đạt") : "Chưa duyệt"), body);
    items.append(li);
  });
  if (!S.review?.issues.length) return [items];
  const issues = list(S.review.issues);
  issues.id = "issues";
  return [items, el("h3", "", `Nhận xét của reviewer ở vòng ${S.review.round}`), issues];
}

function tests(S) {
  if (!S.gate) return empty("Chưa chạy test lần nào.");
  const title = S.gate.passed ? "Lần chạy gần nhất: pass" : `Lần chạy gần nhất: fail (exit ${S.gate.exit})`;
  return [el("h3", "", title), el("pre", "", S.gate.output || "(không có output)")];
}

function diff(S, text) {
  if (!S.commits) return empty("Chưa có commit nào.");
  if (text == null) return empty("Đang tải diff.");
  const pre = el("pre");
  for (const line of text.split("\n")) {
    if (line.startsWith("diff --git ")) pre.append(el("span", "file", line.replace(/^diff --git a\/.* b\//, "")));
    else if (/^(index |--- |\+\+\+ |new file|deleted file)/.test(line)) continue;
    else pre.append(el("span", line[0] === "+" ? "add" : line[0] === "-" ? "del" : "", line + "\n"));
  }
  return [pre];
}

function plan(S) {
  if (!S.plan) return empty("Claude đang lập kế hoạch.");
  const out = [el("p", "", S.plan.summary)];
  for (const [key, name] of [["interfaces", "Interface"], ["steps", "Các bước"], ["out_of_scope", "Không làm"]]) {
    if (S.plan[key].length) out.push(el("h3", "", name), list(S.plan[key]));
  }
  return out;
}

export const PANELS = [
  { id: "criteria", label: "Tiêu chí", draw: criteria },
  { id: "tests", label: "Kết quả test", draw: tests },
  { id: "diff", label: "Code đã đổi", draw: diff },
  { id: "plan", label: "Kế hoạch", draw: plan },
];
