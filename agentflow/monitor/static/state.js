// Turns the events of one run into the state the screen draws. No DOM in here.
import { VERDICT } from "./labels.js";

export const fresh = () => ({
  run: null, steps: [], byId: new Map(), plan: null, gate: null, review: null, finish: null,
  commits: 0, last: 0, alive: true, online: true,
});

/** One handler per event name in events.jsonl: (state, event, its step, latest step). Unknown events are ignored. */
const HANDLERS = {
  run(S, e) { S.run = e; },
  start(S, e) {
    const step = {
      id: e.step, role: e.role, agent: e.agent, model: e.model, effort: e.effort, round: e.round,
      from: e.ts, to: null, state: "", items: [],
    };
    S.steps.push(step);
    S.byId.set(e.step, step);
    if (e.attempt > 1) step.items.push(["note", "Thử lại lần 2."]);
  },
  activity(S, e, step) { step?.items.push([e.kind, e.text]); },
  done(S, e, step) {
    if (!step) return;
    step.to = e.ts;
    step.model = e.model_used ?? step.model;
  },
  error(S, e, step) {
    if (!step) return;
    step.to = e.ts;
    step.state = "fail";
    step.items.push(["error", e.error + (e.will_retry ? "\nSẽ thử lại." : "")]);
  },
  plan(S, e) { S.plan = e.plan; },
  commit(S, e, step, latest) {
    S.commits++;
    latest?.items.push(["note", "Đã commit: " + e.files.join(", ")]);
  },
  violation(S, e, step, latest) {
    latest?.items.push(["error", "Đã hoàn tác, không được sửa các file này: " + e.reverted.join(", ")]);
  },
  gate(S, e, step) {
    S.gate = e;
    if (step) { step.to = e.ts; step.state = e.passed ? "pass" : "fail"; }
  },
  preflight(S, e, step) {
    S.gate = { ...e, passed: e.ok };
    if (!step) return;
    step.to = e.ts;
    step.state = e.ok ? "pass" : "fail";
    step.items.push(e.ok ? ["note", "Thử lệnh test trước khi gọi agent: chạy được."] : ["error", e.reason]);
  },
  config_changed(S, e, step, latest) {
    latest?.items.push(["note", "Có thể ảnh hưởng tới test, nên xem kỹ: " + e.files.join(", ")]);
  },
  review(S, e, step) {
    S.review = e;
    step?.items.push(["note", "Kết luận: " + VERDICT[e.verdict]]);
  },
  finish(S, e, step, latest) {
    S.finish = e;
    if (latest && !latest.to) latest.to = e.ts;
  },
};

export function apply(S, e) {
  S.last = e.ts;
  if (Object.hasOwn(HANDLERS, e.event)) HANDLERS[e.event](S, e, S.byId.get(e.step), S.steps.at(-1));
}

export const nowTs = (S) => (S.finish ? S.finish.ts : S.alive ? Math.max(Date.now() / 1000, S.last) : S.last);
export const liveStep = (S) => (!S.finish && S.alive ? S.steps.findLast((s) => !s.to) : null);
