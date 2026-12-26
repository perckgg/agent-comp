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
  settings.py       đọc và kiểm tra config.toml; config_template.toml là file mẫu
  profiles.py       chọn vai từ profile và --set
  env_file.py       đọc key trong .env cạnh agentflow.py
  paths.py          mọi vị trí ghi đĩa
  console.py        hiển thị tiếng Việt trên console Windows
  process.py        chạy tiến trình con, đọc output
  process_tree.py   dừng một chương trình cùng mọi thứ nó khởi động
  prompts.py        prompt và schema
  agents/           base, claude_code, antigravity, registry
  core/             flow, preflight, workspace, ownership, gate, events; router, state  [mới]
  monitor/          server, runs, static/
  demo.py
tests/              test_flow, test_agents, test_monitor, test_layers
```

| Thành phần | Module |
|---|---|
| CLI | `cli.py`, `check.py`, `config.py`, `settings.py`, `profiles.py` |
| Flow | `core/flow.py`, `core/preflight.py` (điều kiện trước khi chạy), `core/workspace.py` (worktree, commit), `core/ownership.py` (ai được sửa file nào), `core/events.py`, `core/router.py` **[mới]** (chọn bước tiếp theo) |
| Adapter agent | `agents/` |
| Gate | `core/gate.py` |
| Kho dữ liệu **[mới]** | `paths.py` cho đường dẫn, biến môi trường và dung lượng; `core/state.py` **[mới]** cho `state.json` và `control.jsonl` |
| Monitor | `monitor/` |

Quy tắc phụ thuộc, do `tests/test_layers.py` ép buộc:

- `core/` chỉ biết hợp đồng trong `agents/base.py`, không import adapter cụ thể. `agents/registry.py` là nơi duy nhất chọn adapter.
- `monitor/` chỉ dùng `paths.py`, `console.py` và các file dữ liệu, không import `core/`.
- Chỉ `paths.py` được quyết định ghi vào đâu. Module khác không tự gọi `tempfile` hay `Path.home()` (STO-1, STO-2).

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

`ChoDuyet` là **[mới]**. `Preflight` đã có bước kiểm tra dung lượng, chưa chạy thử lệnh test. Ba đường dừng áp dụng ở mọi bước nên không vẽ: `MAX_ROUNDS` khi hết vòng, `ERROR` khi agent lỗi hai lần, `STOPPED` khi người dùng dừng. Dev hoặc tester hai lần liên tiếp không đổi gì cũng thành `STUCK`.

**Preflight** (`core/preflight.py`) chạy theo thứ tự, dừng ở lỗi đầu tiên:

1. Dung lượng ổ dữ liệu và ổ C (STO-3).
2. Repo là git và có commit.
3. Tạo bản sao, chạy `--setup-cmd` nếu có.
4. Chạy lệnh test trên `HEAD` (RUN-5, `baseline_problem` trong `core/gate.py`):

| Kết quả | Hành động |
|---|---|
| Exit 0 | Đi tiếp |
| `pytest` exit 5, không có test nào | Đi tiếp |
| Không tìm thấy chương trình hoặc thiếu module test | Dừng, báo cần cài gì |
| Chạy quá thời gian chờ | Dừng, báo tăng `test_timeout_minutes` |
| Exit khác | Dừng, báo test đang fail sẵn kèm log |

Dừng ở đây thì chưa agent nào được gọi, nên bản sao và branch vừa tạo được xóa luôn. Log vẫn giữ.

Công cụ khác `pytest` không có mã riêng cho "không có test". Với chúng, người dùng dùng `--allow-failing-baseline` hoặc `allow_failing_baseline` trong `config.toml` để đi tiếp.

## 4. Quyền sở hữu file

Sau mỗi lượt, orchestrator so các file đã đổi với quyền của agent. File sai quyền được trả về bản trước, phần còn lại được commit.

| Nhóm file | Tester | Dev | Xử lý |
|---|---|---|---|
| File test, theo `test_globs` | Ghi | Không | Hoàn tác nếu sai |
| Code | Không | Ghi | Hoàn tác nếu sai |
| Cấu hình test và file trùng tên công cụ test, theo `PROTECTED_GLOBS` | Không | Không | Luôn hoàn tác (GATE-4) |
| `pyproject.toml`, `setup.cfg`, `package.json` | Không | Ghi | Giữ, ghi event `config_changed`, đưa vào phần đầu của `gate.md` cho reviewer và nhắc người dùng lúc kết thúc (GATE-5). Đổi phần cấu hình test bên trong thì hoàn tác cả file |
| `.agentflow/` | Đọc | Đọc | Ghi lại mỗi lượt, không bao giờ commit |

`PROTECTED_GLOBS` nằm trong `core/ownership.py`, được xét trước `test_globs`. Nó gồm `pytest.ini`, `tox.ini`, cấu hình Jest, Vitest, Playwright, Mocha, và các file trùng tên công cụ như `pytest.py`, `unittest.py`, `jest.cmd`. Dự án cần đổi các file này thì người dùng tự đổi và commit trước khi chạy.

**File bị git bỏ qua:** dev có thể thêm `pytest.py` vào `.gitignore` rồi tạo file đó. Nó sẽ quyết định kết quả test mà không hiện trong diff. Vì vậy sau lệnh chuẩn bị, orchestrator ghi lại những file test và công cụ test đang bị git bỏ qua. File mới thuộc nhóm này bị xóa sau mỗi lượt và mỗi lần chạy test. Sửa một file có sẵn trong `node_modules` thì chưa phát hiện được.

**Thoát sớm:** code gọi `os._exit(0)` làm tiến trình test kết thúc với mã 0. Với `pytest`, gate yêu cầu thêm file báo cáo mà pytest chỉ ghi ở cuối; không có file này thì không tính là pass.

`pytest.py` nằm trong danh sách vì `python -m pytest` tìm trong thư mục hiện tại trước. Một file trùng tên ở gốc repo sẽ chạy thay cho pytest thật. Đã thử trên máy này với `python -m pip` và một file `pip.py`.

## 5. Dữ liệu trên đĩa

```text
D:\agentflow-data\                  AGENTFLOW_HOME
  config.toml                       cấu hình của người dùng, không bắt buộc
  cache\pip, cache\npm              dùng chung giữa các lần chạy
  check\, demo\                     thư mục làm việc của --check và demo
  tests\                            file tạm khi chạy test của agentflow
  runs\
    <repo>-<YYYYMMDD-HHMMSS>\
      events.jsonl                  nhật ký, chỉ ghi thêm
      state.json                    trạng thái để chạy tiếp  [mới]
      control.jsonl                 lệnh từ người dùng  [mới]
      alive                         nhịp tim, 3 giây một lần
      tmp\                          TEMP của lần chạy, xóa khi kết thúc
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
| `NPM_CONFIG_CACHE` | `cache\npm` |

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

Hai cờ của `claude`, cả hai có trong bản 2.1.330 trên máy này:

- `--no-session-persistence`: không lưu lịch sử phiên lên ổ C (STO-4). Đã dùng, và đã kiểm tra với Claude thật.
- `--restricted`: giới hạn công cụ file trong thư mục làm việc và bỏ qua cài đặt cá nhân, gồm cả hook (SEC-3). Đã thử với Claude và DeepSeek thật trong một git worktree: đọc, tìm, ghi ra ngoài đều bị từ chối, kể cả repo gốc và `.git/hooks`.

**Giới hạn còn lại của SEC-3:** dev viết code, rồi lệnh test chạy code đó với quyền của người dùng. Code này về lý thuyết vẫn đọc được mọi file mà người dùng đọc được. Chặn hẳn thì phải chạy cả lần chạy trong container hoặc máy ảo. `agy` chưa được thử.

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
| `finish` | `status`, `rounds`, `detail`, `config_changes`; `kept` là `false` khi chưa agent nào được gọi và branch đã bị xóa |
| `preflight` | `step`, `ok`, `exit`, `seconds`, `output`, `reason`. Kết quả thử lệnh test trên `HEAD` |
| `config_changed` | `role`, `files` |
| `waiting`, `resume` **[mới]** | Lý do chờ / bước tiếp tục |
| `decide` **[mới]** | `step`, `options`, `choice`, `reason`, `fallback` |

Trường cho ROLE-8: `run` có `roles` (agent, model, effort thật sự dùng và ghi chú của từng vai); **[mới]** `orchestrator`; `start` có `model`, `effort`; `done` có `model_used` khi CLI cho biết. Trường `agents` cũ giữ nguyên.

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

### 6.5 File cấu hình

File `config.toml` trong thư mục dữ liệu, đọc bằng `tomllib` có sẵn từ Python 3.11. `python agentflow.py --settings` tạo file này từ `config_template.toml`, trong đó có đủ mọi setting kèm chú thích:

| Bảng | Nội dung |
|---|---|
| `[run]` | Lệnh test, lệnh chuẩn bị, file của tester, số vòng, thời gian chờ |
| `[storage]` | Ngưỡng dung lượng trống |
| `[monitor]` | Cổng, tự mở trình duyệt |
| `[agents.claude]`, `[agents.deepseek]`, `[agents.antigravity]` | Model, effort, thời gian chờ, đường dẫn CLI hoặc địa chỉ API |
| `[profiles.<tên>.roles]`, `[profiles.<tên>.instructions]` | Ai làm vai nào, chỉ dẫn riêng |

`settings.py` khai báo mỗi bảng bằng một dataclass, nên tên, kiểu và mặc định chỉ nằm ở một chỗ. Test giữ cho file mẫu khớp với mặc định đó. Ví dụ phần chọn vai:

```toml
default_profile = "can-bang"

[profiles.can-bang.roles]
planner  = { agent = "claude",      model = "opus", effort = "high" }
tester   = { agent = "antigravity" }
dev      = { agent = "deepseek",    model = "deepseek-flash[1m]", effort = "max" }
reviewer = { agent = "claude",      model = "opus", effort = "high" }

[profiles.can-bang.instructions]
dev = "Theo quy ước đặt tên có sẵn trong repo."
```

Giá trị trên là ví dụ, chưa đo. Khi chưa có file này, agentflow dùng agent mặc định.

**Thứ tự ưu tiên:** `--set` và cờ dòng lệnh, rồi profile, rồi `[agents.*]`, rồi biến môi trường cũ (`DEEPSEEK_MODEL`, `DEEPSEEK_BASE_URL`), rồi mặc định của CLI.

- File cấu hình không chứa API key. Key nằm trong `.env` cạnh `agentflow.py`, file này bị git bỏ qua. Chỉ nhận tên biến thuộc nhóm bị lọc khỏi lệnh test và agent khác (SEC-1). Có trường lạ thì báo lỗi, không bỏ qua.
- `base_url` của DeepSeek phải là `https://` hoặc địa chỉ trên chính máy này, vì API key được gửi tới đó.
- Đổi agent bằng `--set` thì model và effort cũ của vai đó bị bỏ, vì tên model của agent này vô nghĩa với agent khác.
- Đọc một lần lúc bắt đầu. **[mới]** Lưu vào `state.json` để chạy tiếp. Không tự đọc cấu hình từ repo đích, để agent hoặc repo lạ không đổi được luật.

Mỗi vai thành một `RoleSpec(agent, model, effort, instructions)`. `registry.py` nhận vai cùng `RoleSpec` và tạo một adapter riêng. Quyền lấy từ vai:

| Vai | Quyền | Agent dùng được |
|---|---|---|
| `planner`, `reviewer`, `orchestrator` | Chỉ đọc | `claude`, `deepseek`; `antigravity` chỉ khi V8 đạt |
| `tester` | Ghi file | Cả ba |
| `dev` | Ghi file, chạy lệnh test | `claude`, `deepseek`; `antigravity` chỉ khi V8 đạt |

Sau lượt của vai chỉ đọc, workspace bỏ mọi thay đổi trong bản sao, kể cả commit do agent tự tạo (ROLE-5).

**Cách truyền xuống từng CLI:**

| Agent | Model | Effort | Lưu ý |
|---|---|---|---|
| `claude` | `--model`, nhận tên ngắn như `opus` hoặc tên đầy đủ | `--effort` | Mức model không có thì CLI tự hạ xuống mức gần nhất bên dưới |
| `deepseek` | Đặt cùng lúc các biến `ANTHROPIC_MODEL`, `ANTHROPIC_DEFAULT_OPUS_MODEL`, `ANTHROPIC_DEFAULT_SONNET_MODEL` | Cũng là `--effort`; tài liệu DeepSeek khuyên dùng `max` | DeepSeek chỉ có ba mức `low`, `high`, `max`; `medium` và `xhigh` được tính là `high` |
| `antigravity` | `--model`, tên lấy từ `agy models` | `--effort` | Tên model có thể đã chứa mức, ví dụ đuôi `-medium`. Khi đó không cho đặt thêm effort, vì tài liệu không nói bên nào thắng |

Mỗi adapter có một hàm (`claude_effort`, `deepseek_effort`, `antigravity_effort`) trả về mức thật sự được dùng và lý do nếu khác mức đã chọn. CLI in kết quả này lúc bắt đầu, log và màn hình cũng ghi (ROLE-3). Với Claude, bảng mức dựa trên tài liệu của Claude Code; tên model lạ thì giữ nguyên mức đã chọn.

### 6.6 Chọn bước tiếp theo **[mới]**

Phần chọn bước trong `_develop` tách ra `core/router.py`. Code tính các bước hợp lệ trước, router chỉ chọn trong đó:

| Tình hình | Bước hợp lệ | Luật mặc định |
|---|---|---|
| Test fail | `dev`, `test`, `review`, `escalate` | `dev`; cứ mỗi `review_after_red` lần fail liên tiếp thì `review` |
| Test pass, chưa kiểm định | `review` | `review` |
| Reviewer yêu cầu sửa | `dev`, `test`, `escalate` | Theo kết luận của reviewer |
| Test pass, reviewer duyệt đủ tiêu chí | Kết thúc `APPROVED` | Code quyết định, không hỏi router |
| Hết vòng, hoặc không đổi gì quá `idle_limit` | Kết thúc | Code quyết định, không hỏi router |

Cấu hình thêm vào profile. Hiện file cấu hình còn từ chối bảng này:

```toml
[profiles.can-bang.orchestrator]
mode = "rules"
max_rounds = 6
review_after_red = 2
idle_limit = 2
agent_retries = 1
approve_plan = false      # từ M3
```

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
| A7 | Trên Windows, mỗi agent chạy trong một Job Object | Agent thoát trước hoặc agentflow bị tắt đột ngột thì tiến trình con vẫn bị dừng; `taskkill` không làm được việc này | Thêm khoảng 90 dòng, phần lớn là gọi Windows API |

## 9. Phải thử thật trước khi chốt

| # | Câu hỏi | Cách thử | Nếu không được |
|---|---|---|---|
| V1 | Toàn bộ test và demo có chạy trên Windows? | **Có**, khi `TEMP` và `AGENTFLOW_HOME` được đặt sang ổ D: 23 test pass, demo đạt sau 4 vòng (Python 3.12.10). Với giá trị mặc định, sau STO-1 đến 3: 36 test pass, demo đạt sau 4 vòng, không có file mới trên ổ C | Sửa code, thêm test |
| V2 | `--restricted` có chặn ghi ra ngoài, mà vẫn cho dev chạy lệnh test và giữ đăng nhập? | **Có**, đã thử với cả Claude và DeepSeek, bản 2.1.330 | Đã chốt dùng |
| V3 | `--restricted` có chặn dev sửa `package.json` hoặc `pyproject.toml` không? | **Không chặn**, dev vẫn sửa được | Đã chốt dùng |
| V4 | Output của `agy` có đúng định dạng adapter đang đọc? | `--check`, lưu một mẫu làm test | Sửa adapter |
| V5 | `agy` tốn bao nhiêu dung lượng ổ C? | Đo trước và sau khi cài | Đổi tester sang một phiên Claude Code khác |

| V6 | Bản `agy` cài được có in ra khi bị chuyển hướng output không? | `--check`; các bản đầu trên Windows từng mất output, theo issue 76 thì sửa ở 1.1.1 | Yêu cầu bản mới hơn |
| V7 | Effort có tới được DeepSeek khi đi qua Claude Code không? | **Claude Code 2.1.330 có gửi**, đã xem yêu cầu thật qua một server giả trên máy. Còn phải so token suy luận với DeepSeek thật ở `low` và `max` | Khai báo khả năng của model bằng biến `ANTHROPIC_DEFAULT_OPUS_MODEL_SUPPORTED_CAPABILITIES`, hoặc báo "không rõ" |
| V8 | `agy` có chế độ chỉ đọc, và giới hạn được đúng một lệnh không? | Đọc `agy --help`, thử ghi file ở chế độ đó | Giữ `antigravity` chỉ cho vai `tester` |

## 10. Thứ tự làm và cách kiểm chứng

| Mốc | Việc | Yêu cầu | Kiểm chứng |
|---|---|---|---|
| M1, **xong** | `paths.py`: đổi vị trí mặc định, thêm biến môi trường và kiểm tra dung lượng. Demo và `--check` dùng theo, bỏ `tempfile`. Thêm quy tắc 3 vào `test_layers.py` | STO-1, 2, 3 | Test giả lập ổ đầy; test không có file mới ngoài thư mục dữ liệu |
| M1, **xong** | `process_tree.py`: dừng sạch khi `Ctrl+C`, đóng cửa sổ hoặc chương trình tự kết thúc | CTL-1 | `tests/test_stop.py` gửi `Ctrl+C` thật vào console riêng |
| M1, **xong** | Chạy lại test và demo với giá trị mặc định | V1 | Kịch bản M1 trong spec 1 |
| M2, **xong** | `core/ownership.py`, thêm glob JavaScript, `config_changed` | GATE-4, 5, 6 | `tests/test_guards.py`. Bỏ phần chặn thì cả 6 kiểu gian lận trong đó đều được tính là pass |
| M2, **xong** | Chạy lệnh test trên `HEAD` trước | RUN-5 | `tests/test_guards.py` |
| M2 | Lọc key khỏi log và commit. Cờ `--restricted` đã xong | SEC-2, 3 | Test với CLI giả |
| M2, **xong** | `profiles.py`, `RoleSpec`, `--profile`, `--set`, model và effort trong adapter, log và màn hình, `--check` từng agent | ROLE-1 đến 8, RUN-4 | `tests/test_roles.py`. V6, V7, V8 cần agent thật |
| M2, **xong** | `settings.py`, file mẫu, `--settings` | CFG-1 đến 6 | `tests/test_settings.py` |
| M2 | Tách `core/router.py` với `RulesRouter`, đưa các ngưỡng ra cấu hình | ORC-2, giữ nguyên hành vi mặc định | Test cũ giữ nguyên và vẫn pass; test từng ngưỡng |
| M2 | Chạy 5 đến 10 goal thật, ghi lại lúc phải can thiệp | RUN-3, FLOW | Nhật ký làm đầu vào cho spec workspace |
| M3 | `core/state.py`: `state.json`, `--resume` | CTL-3 | Test ngắt tiến trình ở từng bước rồi chạy tiếp |
| M3 | `control.jsonl`, `--stop`, `--approve-plan` | CTL-4, 5 | Test với agent đóng kịch bản |
| M3 | `--list`, `--clean`, xóa bản sao khi đạt, hiện token | CTL-2, 6, STO-5, 6, MON-5 | Test branch còn nguyên sau khi dọn |
| M3 | `AgentRouter`, chế độ `agent` | ORC-3, 4, 5, 6 | Test với model giả chọn đúng, chọn sai, trả lời "duyệt" và lỗi |
| P1 | Tách vị trí dữ liệu và key theo cách chạy; kiểm tra công cụ còn thiếu; profile chỉ dùng Claude; demo không cần `pytest` | PUB-2 đến 7 | Test hai cách chạy trong `test_storage.py`, `test_env_file.py`; test với `PATH` trống |
| P1 | `pyproject.toml`, README, `LICENSE`, `CHANGELOG.md`, tiếng Anh cho màn hình và file mẫu | PUB-1, 8 đến 11, 13, 14 | Build gói, liệt kê file, cài vào môi trường trống rồi chạy demo |
| P1 | Hai workflow GitHub: chạy test, phát hành | PUB-15, 16 | Phát hành thử lên TestPyPI trước (V9) |
| M4 | Viết spec 3 cho màn hình, rồi mở rộng monitor | WS, SEC-5 | Kịch bản M4 trong spec 1 |

Quy trình cho mỗi việc: chốt yêu cầu trong spec, viết test có nhắc mã yêu cầu, viết code, rồi đổi cột trạng thái trong spec 1 thành "Có".

## 11. Đóng gói và phát hành **[mới]**

Áp dụng cho mốc P1 (PUB). Python vẫn là ngôn ngữ của lõi, vì phần lớn thời gian chạy là chờ agent và test.

### 11.1 Hai cách chạy

`paths.py` nhận ra cách chạy bằng một dấu hiệu: có file `agentflow.py` ngay cạnh package thì là mã nguồn, không có thì là bản đã cài. Gói phát hành vì vậy KHÔNG ĐƯỢC chứa ba file lệnh ở gốc.

| | Từ mã nguồn | Bản đã cài |
|---|---|---|
| Lệnh | `python agentflow.py`, `monitor.py`, `demo.py` | `agentflow`, `agentflow-monitor`, `agentflow-demo` |
| Dữ liệu mặc định | `agentflow-data` ở gốc ổ đĩa chứa mã nguồn | `agentflow-data` trong thư mục người dùng |
| Key | `.env` cạnh `agentflow.py` | `keys.env` trong thư mục dữ liệu |

`AGENTFLOW_HOME` thắng cả hai mặc định dữ liệu. Biến môi trường thắng cả hai file key.

**Trên máy này:** bản đã cài mặc định ghi vào ổ C, nên phải đặt `AGENTFLOW_HOME=D:\agentflow-data` một lần trước khi dùng. `uv` cũng cần `UV_TOOL_DIR`, `UV_CACHE_DIR` và `UV_PYTHON_INSTALL_DIR` trỏ sang ổ D.

### 11.2 Gói

- `pyproject.toml` khai báo tên, phiên bản, `requires-python = ">=3.11"`, ba lệnh, và không có thư viện phụ thuộc. Công cụ build chỉ cần lúc tạo gói, không cài vào máy người dùng.
- Kèm `monitor/static/*` và `config_template.toml`. Đây là hai chỗ dễ thiếu, vì chạy từ mã nguồn vẫn thấy bình thường.
- Tác giả chỉ ghi tên, không ghi email.
- Phiên bản theo dạng `0.MINOR.PATCH`. Khi còn là `0.x`, `MINOR` được phép đổi hành vi, nhưng vẫn phải theo PUB-14.

### 11.3 Quy trình

```mermaid
flowchart LR
    TAG[Tag v0.1.0] --> TEST[Test trên từng<br/>hệ điều hành]
    TEST --> BUILD[Build gói]
    BUILD --> TRY[Cài vào môi trường trống<br/>chạy demo]
    TRY --> OK{Người dùng<br/>bấm duyệt}
    OK --> PYPI[PyPI]
```

- Gói được cài thử phải chính là file được đưa lên, không build lại.
- PyPI nhận gói qua **Trusted Publishing**: GitHub Actions chứng minh nó thuộc repo này, nên không cần lưu token.
- PyPI không cho đăng lại một số phiên bản đã dùng. Bản lỗi thì đánh dấu thu hồi rồi phát hành số mới.

**Người dùng phải tự làm:** tạo tài khoản PyPI, khai báo repo này trong Trusted Publishing, và bấm duyệt mỗi bản.

### 11.4 Quyết định và phần phải thử

| # | Quyết định | Lý do | Đánh đổi |
|---|---|---|---|
| A8 | Phát hành qua PyPI, chưa làm file `.exe` | Người dùng đã phải có `git` và CLI của agent; một gói dùng cho mọi hệ điều hành | Cần Python hoặc `uv` |
| A9 | Bản đã cài lưu dữ liệu trong thư mục người dùng | Luôn có quyền ghi và dễ đoán | Trên Windows thường là ổ C, đường dẫn dài hơn. STO-3 vẫn chặn khi ổ gần đầy |
| A10 | Key ở `keys.env`, không phải `.env` | App đích không vô tình nạp nhầm key | Khác với tên quen thuộc |

| # | Câu hỏi | Cách thử | Nếu không được |
|---|---|---|---|
| V9 | Gói cài được và demo chạy trên máy sạch? | TestPyPI, rồi Windows Sandbox hoặc máy ảo của GitHub | Sửa trước khi lên PyPI |
| V10 | `Ctrl+C`, dừng tiến trình con và toàn bộ test có đạt trên Linux, macOS? | Máy chạy tự động của GitHub | Không công bố hỗ trợ hệ đó (PUB-15) |
| V11 | Đường dẫn trong thư mục người dùng có vượt 260 ký tự với `node_modules` không? | Chạy lệnh cài đặt của một repo JavaScript thật | Khuyên đặt `AGENTFLOW_HOME` ở đường dẫn ngắn |
