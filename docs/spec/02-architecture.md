# Spec 2: Kiến trúc agentflow

Trạng thái: bản nháp, chờ duyệt. Ngày 2026-12-25.
Yêu cầu tương ứng: [01-features.md](01-features.md). Mã trong ngoặc, ví dụ (CTL-3), trỏ về đó.

Phần nào chưa có trong code được ghi **[mới]**.

## 1. Nguyên tắc

1. **Luật cứng nằm trong code, không nằm trong model.** Chạy test, commit, quyền sửa file, giới hạn vòng và điều kiện "Đã đạt" luôn do code quyết định. Một model có thể được giao chọn bước tiếp theo, nhưng chỉ trong các bước code cho phép (mục 6.6).
2. **Tin file và exit code, không tin lời agent.** Agent nói "đã xong" không có giá trị.
3. **CLI là lõi, màn hình là lớp ngoài.** Tắt màn hình thì lần chạy vẫn tiếp tục (MON-4, WS-4).
4. **Trạng thái nằm trên đĩa.** Tiến trình chết lúc nào cũng dựng lại được (CTL-3).
5. **Chỉ dùng thư viện chuẩn của Python**, trừ `pytest` để chạy test. Ít cài đặt và tốn ít dung lượng.

## 2. Tổng quan

```mermaid
flowchart LR
    U[Người dùng] --> CLI[agentflow.py<br/>CLI]
    U --> WEB[Trình duyệt]
    WEB <--> MON[monitor.py<br/>127.0.0.1]
    CLI --> FLOW[Flow<br/>orchestrator]
    FLOW --> CL[Claude<br/>kế hoạch, kiểm định]
    FLOW --> AG[Antigravity<br/>viết test]
    FLOW --> DS[DeepSeek<br/>viết code]
    FLOW --> GATE[Lệnh test]
    CL & AG & DS & GATE --> WT[(Bản sao repo<br/>git worktree)]
    FLOW -- ghi --> LOG[(events.jsonl<br/>state.json)]
    LOG -- đọc --> MON
    MON -. lệnh, mới .-> CTL[(control.jsonl)]
    CTL -. đọc, mới .-> FLOW
```

| Thành phần | Trách nhiệm | Không được làm |
|---|---|---|
| CLI | Đọc tham số, kiểm tra điều kiện đầu vào, tạo Flow | Chứa luật chuyển bước |
| Flow | Chuyển bước, quyền sở hữu file, commit, dừng | Biết chi tiết CLI của từng agent |
| Adapter agent | Gọi CLI của agent, đổi output thành event chung | Commit, quyết định pass hay fail |
| Gate | Chạy lệnh test, trả về pass và log | Sửa code |
| Kho dữ liệu **[mới]** | Đường dẫn, dung lượng, trạng thái, dọn dẹp | Gọi agent |
| Monitor | Hiển thị; ở M4 chuyển lệnh của người dùng | Tự thay đổi lần chạy |

### Bố cục mã nguồn

Trạng thái: đã tách từ các file đơn ở gốc sang package ngày 2026-12-25. Hành vi, lệnh chạy và định dạng `events.jsonl` giữ nguyên. Hướng dẫn cho người sửa mã: [DEVELOPMENT.md](../DEVELOPMENT.md).

```text
agentflow.py, monitor.py, demo.py   lệnh chạy, giữ nguyên như cũ
agentflow/
  __main__.py       python -m agentflow
  cli.py            đọc tham số
  check.py          --check
  config.py         cấu hình một lần chạy
  profiles.py       đọc config.toml, --profile, --set  [mới]
  paths.py          mọi vị trí ghi đĩa
  console.py        hiển thị tiếng Việt trên console Windows
  process.py        chạy và dừng tiến trình con
  prompts.py        prompt và schema
  agents/           base, claude_code, antigravity, registry
  core/             flow, workspace, gate, events; router, state  [mới]
  monitor/          server, runs, static/
  demo.py
tests/              test_flow, test_agents, test_monitor, test_layers
```

| Thành phần | Module |
|---|---|
| CLI | `cli.py`, `check.py`, `config.py`, `profiles.py` **[mới]** |
| Flow | `core/flow.py`, `core/workspace.py` (worktree, commit, quyền sở hữu file), `core/events.py`, `core/router.py` **[mới]** (chọn bước tiếp theo) |
| Adapter agent | `agents/` |
| Gate | `core/gate.py` |
| Kho dữ liệu **[mới]** | `paths.py` cho đường dẫn, biến môi trường và dung lượng; `core/state.py` **[mới]** cho `state.json` và `control.jsonl` |
| Monitor | `monitor/` |

Quy tắc phụ thuộc. Hai quy tắc đầu do `tests/test_layers.py` ép buộc:

- `core/` chỉ biết hợp đồng trong `agents/base.py`, không import adapter cụ thể. `agents/registry.py` là nơi duy nhất chọn adapter.
- `monitor/` chỉ dùng `paths.py`, `console.py` và các file dữ liệu, không import `core/`.
- Chỉ `paths.py` được quyết định ghi vào đâu. Module khác không tự gọi `tempfile` hay `Path.home()` (STO-1, STO-2). **Chưa đạt:** `check.py` và `demo.py` còn gọi `tempfile`, và chưa có test cho quy tắc này. Làm cùng STO-2.

## 3. Vòng đời một lần chạy

```mermaid
stateDiagram-v2
    [*] --> Preflight
    Preflight --> [*]: thiếu dung lượng hoặc test hỏng sẵn
    Preflight --> Plan
    Plan --> ChoDuyet: có --approve-plan
    ChoDuyet --> WriteTest: duyệt
    ChoDuyet --> STOPPED: từ chối
    Plan --> WriteTest
    WriteTest --> RedCheck
    RedCheck --> WriteTest: test pass sẵn hoặc không có test, thử thêm 1 lần
    RedCheck --> STUCK: vẫn vậy ở lần 2
    RedCheck --> Dev: test fail đúng như mong đợi
    Dev --> Gate
    Gate --> Dev: fail lần lẻ
    Gate --> Review: pass, hoặc fail lần chẵn
    Review --> APPROVED: duyệt, test pass, đủ tiêu chí
    Review --> Dev: cần sửa code
    Review --> FixTest: cần sửa test
    FixTest --> Gate
    Review --> ESCALATED: cần người quyết định
```

`Preflight` và `ChoDuyet` là **[mới]**. Ba đường dừng áp dụng ở mọi bước nên không vẽ: `MAX_ROUNDS` khi hết vòng, `ERROR` khi agent lỗi hai lần, `STOPPED` khi người dùng dừng. Dev hoặc tester hai lần liên tiếp không đổi gì cũng thành `STUCK`.

**Preflight [mới]** chạy theo thứ tự, dừng ở lỗi đầu tiên:

1. Dung lượng ổ dữ liệu và ổ C (STO-3).
2. Repo là git và có commit.
3. Tạo bản sao, chạy `--setup-cmd` nếu có.
4. Chạy lệnh test trên `HEAD` (RUN-5):

| Kết quả | Hành động |
|---|---|
| Exit 0 | Đi tiếp |
| `pytest` exit 5, không có test nào | Đi tiếp |
| Không tìm thấy chương trình hoặc thiếu module test | Dừng, báo cần cài gì |
| Exit khác | Dừng, báo test đang fail sẵn kèm log |

Công cụ khác `pytest` không có mã riêng cho "không có test". Với chúng, người dùng dùng `--allow-failing-baseline` **[mới]** để đi tiếp.

## 4. Quyền sở hữu file

Sau mỗi lượt, orchestrator so các file đã đổi với quyền của agent. File sai quyền được trả về bản trước, phần còn lại được commit.

| Nhóm file | Tester | Dev | Xử lý |
|---|---|---|---|
| File test, theo `test_globs` | Ghi | Không | Hoàn tác nếu sai |
| Code | Không | Ghi | Hoàn tác nếu sai |
| Cấu hình test, theo `protected_globs` **[mới]** | Không | Không | Luôn hoàn tác (GATE-4) |
| `pyproject.toml`, `setup.cfg`, `package.json` | Không | Ghi | Giữ, ghi event `config_changed` **[mới]** và đưa vào phần đầu của `gate.md` cho reviewer (GATE-5) |
| `.agentflow/` | Đọc | Đọc | Ghi lại mỗi lượt, không bao giờ commit |

`protected_globs` mặc định: `pytest.ini`, `.pytest.ini`, `tox.ini`, `pytest.py`, `pytest/*`, `jest.config.*`, `vitest.config.*`. `protected_globs` được xét trước `test_globs`. Dự án cần đổi các file này thì người dùng tự đổi và commit trước khi chạy.

`pytest.py` nằm trong danh sách vì `python -m pytest` tìm trong thư mục hiện tại trước. Một file trùng tên ở gốc repo sẽ chạy thay cho pytest thật. Đã thử trên máy này với `python -m pip` và một file `pip.py`.

## 5. Dữ liệu trên đĩa

```text
D:\agentflow-data\                  AGENTFLOW_HOME  [mới]
  config.toml                       profile của người dùng  [mới]
  cache\pip, cache\npm              dùng chung giữa các lần chạy  [mới]
  runs\
    <repo>-<YYYYMMDD-HHMMSS>\
      events.jsonl                  nhật ký, chỉ ghi thêm
      state.json                    trạng thái để chạy tiếp  [mới]
      control.jsonl                 lệnh từ người dùng  [mới]
      alive                         nhịp tim, 3 giây một lần
      tmp\                          TEMP của lần chạy, xóa khi kết thúc  [mới]
      wt\                           bản sao repo, xóa khi "Đã đạt"
```

**Vì sao ở gốc ổ đĩa, không nằm trong thư mục agentflow:**

- Đường dẫn ngắn, tránh giới hạn 260 ký tự của Windows khi có `node_modules`.
- Claude Code và `pytest` tìm cấu hình ở các thư mục cha. Đặt bản sao bên trong agentflow thì cấu hình của agentflow có thể lẫn vào dự án đích.

**Biến môi trường** truyền cho agent, lệnh cài đặt và gate (STO-2):

| Biến | Giá trị |
|---|---|
| `TEMP`, `TMP`, `TMPDIR` | `runs\<mã>\tmp` |
| `PIP_CACHE_DIR` | `cache\pip` |
| `npm_config_cache` | `cache\npm` |

**Phần vẫn nằm trên ổ C:** bản cài Claude Code và `agy`, thông tin đăng nhập của chúng, và log riêng của `agy` nếu có. Đo dung lượng `agy` trước và sau khi cài ở M2.

**Phần thường lớn nhất** là thư viện cài trong bản sao, như `node_modules`. Bản sao git dùng chung lịch sử với repo gốc nên chỉ tốn thêm phần file làm việc.

## 6. Hợp đồng giữa các phần

### 6.1 Agent

```python
class Agent(Protocol):
    name: str
    def run(self, prompt: str, cwd: Path, schema: dict | None, emit: Emit) -> dict: ...
```

- `emit(kind, text)` với `kind` là `text`, `tool`, `error` hoặc `log`.
- Có `schema` thì trả về dict đúng schema. Không có thì trả về `{"text": ...}`.
- Mọi lỗi không hoàn thành được lượt PHẢI là `AgentError`.

Thêm một agent mới là thêm một class theo hợp đồng này, không sửa Flow.

| Agent | Lệnh | Quyền |
|---|---|---|
| Claude | `claude -p`, stream JSON | `Read`, `Grep`, `Glob` |
| DeepSeek | `claude -p` với địa chỉ API của DeepSeek | Như trên, thêm `Edit`, `Write` và đúng lệnh test |
| Antigravity | `agy -p --mode accept-edits --sandbox` | Theo sandbox của `agy` |

**[mới]** Thêm hai cờ cho `claude`, cả hai có trong bản 2.1.330 trên máy này:

- `--no-session-persistence`: không lưu lịch sử phiên lên ổ C (STO-4).
- `--restricted`: giới hạn công cụ file trong thư mục làm việc và bỏ qua cài đặt cá nhân (SEC-3). Phải thử thật trước khi chốt, xem mục 9.

### 6.2 events.jsonl

Mỗi dòng là một JSON có `ts`, `event`, `round`. Chỉ ghi thêm, không sửa dòng cũ. Đây là nguồn duy nhất của màn hình.

| Event | Trường chính |
|---|---|
| `run` | `goal`, `repo`, `branch`, `worktree`, `base`, `max_rounds`, `test_cmd`, `agents` |
| `start`, `done`, `error` | `role`, `step`; thêm `agent`, `attempt` / `seconds`, `usage` / `error`, `will_retry` |
| `activity` | `role`, `step`, `kind`, `text` |
| `plan` | `plan` |
| `commit`, `violation` | `role`; `files` / `reverted` |
| `gate` | `step`, `passed`, `exit`, `seconds`, `output` |
| `review` | `step`, `verdict`, `issues`, `criteria` |
| `finish` | `status`, `rounds`, `detail` |
| `preflight`, `config_changed`, `waiting`, `resume` **[mới]** | Kết quả kiểm tra / `files` / lý do chờ / bước tiếp tục |
| `decide` **[mới]** | `step`, `options`, `choice`, `reason`, `fallback` |

Trường thêm cho ROLE-8 **[mới]**: `run` có `roles` (agent, model, effort của từng vai) và `orchestrator`; `start` có `model`, `effort`; `done` có `model_used` khi CLI cho biết. Trường `agents` cũ giữ nguyên.

Quy tắc tương thích: chỉ thêm event hoặc trường mới, không đổi nghĩa cái cũ. Màn hình bỏ qua event lạ. Sau `finish` có thể có `resume`, khi đó lần chạy được coi là đang chạy lại.

**Lọc key [mới] (SEC-2):** trước khi ghi event, thay mọi giá trị của biến môi trường chứa key nhà cung cấp bằng `***`. Trước mỗi commit, từ chối file có chứa các giá trị đó.

### 6.3 state.json **[mới]**

Ghi sau mỗi bước hoàn tất, bằng cách ghi file tạm rồi đổi tên, để mất điện không làm hỏng file.

```json
{
  "version": 1,
  "phase": "dev",
  "round": 3, "step": 11, "idle": 0, "red": 1,
  "base": "<commit gốc>", "head": "<commit mới nhất>",
  "criteria": 4,
  "feedback": "...",
  "board": { "goal": "...", "plan": "...", "dev_notes": "..." },
  "config": { "repo": "...", "test_cmd": "...", "roles": {}, "orchestrator": {} }
}
```

`phase` là bước **sẽ chạy tiếp theo**. Không lưu key trong file này.

**Chạy tiếp (CTL-3):**

1. Từ chối nếu `alive` còn mới hơn 15 giây, vì lần chạy đó vẫn đang sống.
2. Bản sao còn thì đưa về `head`; mất thì tạo lại từ branch và chạy lại lệnh cài đặt.
3. Ghi event `resume`, tiếp tục từ `phase`.

Phần agent làm dở trong bước bị ngắt sẽ bị bỏ. `ESCALATED` không chạy tiếp được, vì cần sửa goal và tạo lần chạy mới. `MAX_ROUNDS` chạy tiếp được với `--max-rounds` lớn hơn. `--resume` nhận `--set`, nên khi hết quota có thể đổi vai đó sang agent hoặc model khác rồi chạy tiếp.

### 6.4 control.jsonl **[mới]**

```json
{"ts": 1766630000.0, "cmd": "stop"}
```

`cmd` là `stop`, `approve` hoặc `reject`. Orchestrator đọc file này trong vòng chờ 0,25 giây đã có sẵn khi chạy tiến trình con (`process.py`), và khi đang chờ duyệt. Lệnh có từ trước lúc `--resume` bị bỏ qua.

Dùng file thay vì tín hiệu hệ điều hành vì Windows không gửi `Ctrl+C` sang cửa sổ khác một cách ổn định. CLI và workspace nhờ vậy dùng chung một đường.

### 6.5 Cấu hình vai, model và effort **[mới]**

File `config.toml` trong thư mục dữ liệu, đọc bằng `tomllib` có sẵn từ Python 3.11:

```toml
default_profile = "can-bang"

[profiles.can-bang.roles]
planner  = { agent = "claude",      model = "opus", effort = "high" }
tester   = { agent = "antigravity" }
dev      = { agent = "deepseek",    model = "deepseek-flash[1m]", effort = "max" }
reviewer = { agent = "claude",      model = "opus", effort = "high" }

[profiles.can-bang.instructions]
dev = "Theo quy ước đặt tên có sẵn trong repo."

[profiles.can-bang.orchestrator]
mode = "rules"
max_rounds = 6
review_after_red = 2
idle_limit = 2
agent_retries = 1
approve_plan = false
```

Giá trị trên là ví dụ, chưa đo. Khi chưa có file này, agentflow chạy như hiện nay.

**Thứ tự ưu tiên:** `--set` và cờ dòng lệnh, rồi profile, rồi biến môi trường cũ (`DEEPSEEK_MODEL`), rồi mặc định của CLI.

- File cấu hình không chứa API key. Có trường lạ thì báo lỗi, không bỏ qua.
- Đọc một lần lúc bắt đầu rồi lưu vào `state.json`. Không tự đọc cấu hình từ repo đích, để agent hoặc repo lạ không đổi được luật.

Mỗi vai thành một `RoleSpec(agent, model, effort, instructions)`. `registry.py` nhận vai cùng `RoleSpec` và tạo một adapter riêng. Quyền lấy từ vai:

| Vai | Quyền | Agent dùng được |
|---|---|---|
| `planner`, `reviewer`, `orchestrator` | Chỉ đọc | `claude`, `deepseek`; `antigravity` chỉ khi V8 đạt |
| `tester` | Ghi file | Cả ba |
| `dev` | Ghi file, chạy lệnh test | `claude`, `deepseek`; `antigravity` chỉ khi V8 đạt |

Sau lượt của vai chỉ đọc, workspace bỏ mọi thay đổi trong bản sao (ROLE-5).

**Cách truyền xuống từng CLI:**

| Agent | Model | Effort | Lưu ý |
|---|---|---|---|
| `claude` | `--model`, nhận tên ngắn như `opus` hoặc tên đầy đủ | `--effort` | Mức model không có thì CLI tự hạ xuống mức gần nhất bên dưới |
| `deepseek` | Đặt cùng lúc các biến `ANTHROPIC_MODEL`, `ANTHROPIC_DEFAULT_OPUS_MODEL`, `ANTHROPIC_DEFAULT_SONNET_MODEL` | `CLAUDE_CODE_EFFORT_LEVEL`; tài liệu DeepSeek khuyên dùng `max` | DeepSeek chỉ có ba mức `low`, `high`, `max`; `medium` và `xhigh` được tính là `high`. Claude Code có thể không gửi effort với tên model lạ (V7) |
| `antigravity` | `--model`, tên lấy từ `agy models` | `--effort` | Tên model có thể đã chứa mức, ví dụ đuôi `-medium`. Khi đó không cho đặt thêm effort, vì tài liệu không nói bên nào thắng |

Mỗi adapter có hàm `effective_effort(model, effort)` trả về mức thật sự được dùng, hoặc "không rõ". CLI in kết quả này lúc bắt đầu (ROLE-3).

### 6.6 Chọn bước tiếp theo **[mới]**

Phần chọn bước trong `_develop` tách ra `core/router.py`. Code tính các bước hợp lệ trước, router chỉ chọn trong đó:

| Tình hình | Bước hợp lệ | Luật mặc định |
|---|---|---|
| Test fail | `dev`, `test`, `review`, `escalate` | `dev`; đủ `review_after_red` lần thì `review` |
| Test pass, chưa kiểm định | `review` | `review` |
| Reviewer yêu cầu sửa | `dev`, `test`, `escalate` | Theo kết luận của reviewer |
| Test pass, reviewer duyệt đủ tiêu chí | Kết thúc `APPROVED` | Code quyết định, không hỏi router |
| Hết vòng, hoặc không đổi gì quá `idle_limit` | Kết thúc | Code quyết định, không hỏi router |

- **`RulesRouter`** làm đúng cột "Luật mặc định". Với cấu hình mặc định, kết quả phải giống hệt code hiện tại.
- **`AgentRouter`** (M3) chỉ gọi model khi có từ hai bước hợp lệ trở lên. Đầu vào là kế hoạch, các bước đã qua, log test và nhận xét của reviewer. Đầu ra theo schema `{choice, reason, instructions}`. `instructions` được nối vào `feedback.md` cho agent nhận việc.
- `AgentRouter` lỗi hoặc chọn sai thì `RulesRouter` quyết định lần đó, event `decide` ghi `fallback: true`.

Chi phí của chế độ `agent` là thêm tối đa một lượt gọi model mỗi vòng, hoặc hai nếu vòng đó có kiểm định.

## 7. Workspace (M4)

`agentflow/monitor/` được mở rộng, không viết server mới. Các đường `GET` hiện có giữ nguyên.

| Đường mới | Tác dụng | Tương đương CLI |
|---|---|---|
| `POST /api/runs` | Khởi động `agentflow.py` thành tiến trình riêng | `agentflow.py --repo ...` |
| `POST /api/runs/<mã>/control` | Ghi một dòng vào `control.jsonl` | `--stop`, duyệt kế hoạch |
| `POST /api/runs/<mã>/resume` | Khởi động lại tiến trình | `--resume` |
| `DELETE /api/runs/<mã>` | Dọn dẹp | `--clean` |

**Bảo mật (SEC-5):** tạo lần chạy nghĩa là chạy một lệnh bất kỳ trên máy, nên mọi đường thay đổi dữ liệu phải qua đủ ba lớp:

1. `Host` là `127.0.0.1` hoặc `localhost`, như hiện nay.
2. `Origin` đúng với địa chỉ của monitor.
3. Token ngẫu nhiên tạo lúc khởi động, nhúng trong trang và gửi lại bằng header riêng.

## 8. Quyết định kiến trúc

| # | Quyết định | Lý do | Đánh đổi |
|---|---|---|---|
| A1 | Mặc định điều phối bằng luật; model điều phối là tùy chọn và chỉ chọn trong các bước hợp lệ | Lặp lại được, có điểm dừng, "Đã đạt" luôn cùng một nghĩa | Kể cả khi có model điều phối, luồng vẫn xoay quanh test, code, kiểm định |
| A2 | Bản sao bằng git worktree, không dùng container | Nhẹ, không cần Docker | Không cách ly khi chạy test |
| A3 | File trên đĩa, không dùng cơ sở dữ liệu | Đọc được bằng mắt, không cần cài đặt | Chỉ hợp với một máy, vài lần chạy cùng lúc |
| A4 | CLI trước, workspace sau | Rủi ro lớn nhất nằm ở agent thật và Windows | Phải dùng dòng lệnh cho tới M4 |
| A5 | Dữ liệu ở `D:\agentflow-data` | Ổ C còn khoảng 11 GB, ổ D còn 91 GB | Thêm một thư mục ở gốc ổ D |
| A6 | Quyền gắn với vai, model gắn với cấu hình | Đổi model không làm thay đổi mức an toàn | Một số tổ hợp agent và vai bị chặn |

## 9. Phải thử thật trước khi chốt

| # | Câu hỏi | Cách thử | Nếu không được |
|---|---|---|---|
| V1 | Toàn bộ test và demo có chạy trên Windows? | **Có**, khi `TEMP` và `AGENTFLOW_HOME` được đặt sang ổ D: 23 test pass, demo đạt sau 4 vòng (Python 3.12.10). Còn phải thử với giá trị mặc định sau STO-1, STO-2 | Sửa code, thêm test |
| V2 | `--restricted` có chặn ghi ra ngoài, mà vẫn cho dev chạy lệnh test và giữ đăng nhập? | Hai lượt gọi nhỏ, một cho Claude, một cho DeepSeek | Dùng quyền theo đường dẫn trong `--allowedTools` |
| V3 | `--restricted` có chặn dev sửa `package.json` hoặc `pyproject.toml` không? | Gọi dev sửa thử hai file | Như V2 |
| V4 | Output của `agy` có đúng định dạng adapter đang đọc? | `--check`, lưu một mẫu làm test | Sửa adapter |
| V5 | `agy` tốn bao nhiêu dung lượng ổ C? | Đo trước và sau khi cài | Đổi tester sang một phiên Claude Code khác |

| V6 | Bản `agy` cài được có in ra khi bị chuyển hướng output không? | `--check`; các bản đầu trên Windows từng mất output, theo issue 76 thì sửa ở 1.1.1 | Yêu cầu bản mới hơn |
| V7 | Effort có tới được DeepSeek khi đi qua Claude Code không? | Chạy cùng một câu với `low` và `max`, so token suy luận | Khai báo khả năng của model bằng biến `ANTHROPIC_DEFAULT_OPUS_MODEL_SUPPORTED_CAPABILITIES`, hoặc báo "không rõ" |
| V8 | `agy` có chế độ chỉ đọc, và giới hạn được đúng một lệnh không? | Đọc `agy --help`, thử ghi file ở chế độ đó | Giữ `antigravity` chỉ cho vai `tester` |

## 10. Thứ tự làm và cách kiểm chứng

| Mốc | Việc | Yêu cầu | Kiểm chứng |
|---|---|---|---|
| M1 | `paths.py`: đổi vị trí mặc định, thêm biến môi trường và kiểm tra dung lượng. Demo và `--check` dùng theo, bỏ `tempfile`. Thêm quy tắc 3 vào `test_layers.py` | STO-1, 2, 3 | Test giả lập ổ đầy; test không có file mới ngoài thư mục dữ liệu |
| M1 | Chạy lại test và demo với giá trị mặc định | V1 | Kịch bản M1 trong spec 1 |
| M2 | `protected_globs`, thêm glob JavaScript, `config_changed` | GATE-4, 5, 6 | Test dev tạo `pytest.py`; test tester viết `a.test.js` |
| M2 | Chạy lệnh test trên `HEAD` trước | RUN-5 | Test lệnh sai tên, test cũ fail, repo chưa có test |
| M2 | Cờ mới của `claude`, `--check` từng agent, lọc key | STO-4, SEC-2, 3, RUN-4 | V2, V3 và test với CLI giả |
| M2 | `profiles.py`, `RoleSpec`, `--profile`, `--set`, model và effort trong adapter, log và màn hình | ROLE-1 đến 8 | Test CLI giả nhận đúng cờ; test cấu hình sai; V6, V7, V8 |
| M2 | Tách `core/router.py` với `RulesRouter`, đưa các ngưỡng ra cấu hình | ORC-1, 2 | Test cũ giữ nguyên và vẫn pass; test từng ngưỡng |
| M2 | Chạy 5 đến 10 goal thật, ghi lại lúc phải can thiệp | RUN-3, FLOW | Nhật ký làm đầu vào cho spec workspace |
| M3 | `core/state.py`: `state.json`, `--resume` | CTL-3 | Test ngắt tiến trình ở từng bước rồi chạy tiếp |
| M3 | `control.jsonl`, `--stop`, `--approve-plan` | CTL-4, 5 | Test với agent đóng kịch bản |
| M3 | `--list`, `--clean`, xóa bản sao khi đạt, hiện token | CTL-2, 6, STO-5, 6, MON-5 | Test branch còn nguyên sau khi dọn |
| M3 | `AgentRouter`, chế độ `agent` | ORC-3, 4, 5, 6 | Test với model giả chọn đúng, chọn sai, trả lời "duyệt" và lỗi |
| M4 | Viết spec 3 cho màn hình, rồi mở rộng monitor | WS, SEC-5 | Kịch bản M4 trong spec 1 |

Quy trình cho mỗi việc: chốt yêu cầu trong spec, viết test có nhắc mã yêu cầu, viết code, rồi đổi cột trạng thái trong spec 1 thành "Có".
