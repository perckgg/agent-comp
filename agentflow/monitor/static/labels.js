// Everything the screen calls by name: roles, agents, outcomes. A new role or status starts here.

/** One lane each, top to bottom. `doing` completes "<agent> đang ...". */
export const ROLES = [
  { id: "plan", label: "Kế hoạch", doing: "lập kế hoạch" },
  { id: "test", label: "Viết test", doing: "viết test" },
  { id: "dev", label: "Viết code", doing: "viết code" },
  { id: "gate", label: "Chạy test", doing: "chạy test" },
  { id: "review", label: "Kiểm định", doing: "kiểm định" },
];
export const role = (id) => ROLES.find((r) => r.id === id);

/** Agent name to CSS class (colors are in style.css). Anything else gets the neutral "machine". */
const TONE = { Claude: "claude", Antigravity: "agy", DeepSeek: "deepseek" };
export const tone = (roleId, agent) => (roleId === "gate" ? "machine" : TONE[agent] || "machine");

/** "DeepSeek (deepseek-flash, effort max)", leaving out what was not chosen. */
export const who = ({ agent, model, effort }) => {
  const details = [model, effort && `effort ${effort}`].filter(Boolean).join(", ");
  return details ? `${agent} (${details})` : agent;
};

/** Result.status in core/flow.py to [title, CSS class]. */
export const END = {
  APPROVED: ["Đã đạt", "good"],
  ESCALATED: ["Cần bạn quyết định", "bad"],
  STUCK: ["Bị kẹt", "bad"],
  MAX_ROUNDS: ["Hết số vòng cho phép", "bad"],
  ERROR: ["Dừng vì lỗi", "bad"],
  STOPPED: ["Bạn đã dừng", "bad"],
};

export const VERDICT = {
  approve: "Duyệt",
  fix_code: "Yêu cầu sửa code",
  fix_tests: "Yêu cầu sửa test",
  escalate: "Chuyển cho bạn quyết định",
};
