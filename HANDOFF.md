# Handoff: agentflow chạy local trên Windows

Ba agent làm việc nối tiếp, không cần prompt giữa chừng. Claude lập kế hoạch và kiểm định, Antigravity viết test, DeepSeek viết code. `agentflow.py` điều phối và tự chạy test. `monitor.py` là màn hình theo dõi trên trình duyệt.

Cần Windows 10 trở lên, Python 3.11 trở lên và Git. Không cần Node hay thư viện ngoài, trừ `pytest` để chạy test. Mọi lệnh dưới đây dùng PowerShell.

## 1. Xem thử màn hình trước (khoảng 2 phút, miễn phí)

Giải nén, mở PowerShell trong thư mục `agentflow`:

```powershell
python -m pip install pytest
python -m pytest -q        # phải pass hết
python monitor.py          # tự mở http://127.0.0.1:8765, để nguyên cửa sổ này
```

Mở PowerShell thứ hai, cùng thư mục:

```powershell
python demo.py
```

Demo dùng agent đóng kịch bản sẵn, không gọi model nào. Nếu màn hình chạy tới "Đã đạt sau 4 vòng" thì Python, Git và monitor đều ổn. Trong lần chạy này dev cố tình sửa test ở vòng 2 và bị hoàn tác, để bạn thấy cơ chế đó.

## 2. Kết nối ba agent

| Agent | Cài | Đăng nhập |
|---|---|---|
| Claude | `irm https://claude.ai/install.ps1 \| iex` | Chạy `claude` một lần, chọn tài khoản claude.ai. Gói Pro trở lên, không cần API key |
| Antigravity (không bắt buộc) | `winget install Google.AntigravityCLI` | Chạy `agy` một lần, đăng nhập Google |
| DeepSeek | Không cần cài, chạy trong Claude Code | Cần API key từ platform.deepseek.com |

Nếu thiếu Git: `winget install Git.Git`. Git for Windows là bắt buộc, vì agent dev chạy test qua Git Bash. Cài xong phải mở PowerShell mới.

Ghi key DeepSeek vào file `.env` nằm cạnh `agentflow.py`, chưa có thì tạo mới. File này không vào git:

```text
DEEPSEEK_API_KEY=key-của-bạn
```

```powershell
python agentflow.py --check
```

Biến môi trường đã đặt sẵn thì thắng file `.env`. agentflow không đọc `.env` của repo mà agent đang làm.

`--check` gọi thật từng agent đang được chọn bằng một việc rất nhỏ. Chỉ đi tiếp khi mọi dòng đều `PASS`.

### Chọn agent, model và effort cho từng vai

Có bốn vai: `planner`, `tester`, `dev`, `reviewer`. Đổi cho một lần chạy bằng `--set`. Ví dụ không cài `agy` thì giao việc viết test cho Claude:

```powershell
python agentflow.py --check --set tester.agent=claude --set tester.model=sonnet --set dev.effort=max
```

### File cấu hình

Mọi thứ dùng lâu dài nằm trong một file. Lệnh này tạo file nếu chưa có, rồi in ra các giá trị đang dùng:

```powershell
python agentflow.py --settings
notepad D:\agentflow-data\config.toml
```

| Muốn đổi | Sửa ở bảng |
|---|---|
| Lệnh test, số vòng, thời gian chờ test | `[run]` |
| Model, effort, thời gian chờ, đường dẫn CLI của một agent | `[agents.claude]`, `[agents.deepseek]`, `[agents.antigravity]` |
| Ai làm vai nào | `[profiles.*]`, và `default_profile` để chọn |
| Ngưỡng dung lượng trống | `[storage]` |
| Cổng của monitor | `[monitor]` |

- Cờ trên dòng lệnh thắng file. Dùng profile khác cho một lần chạy: `--profile <tên>`.
- Model và effort ghi ở vai thắng model và effort ghi ở agent.
- Effort: `low`, `medium`, `high`, `xhigh`, `max`. Mức nào agent không có thì agentflow in ra mức thật sự dùng.
- `antigravity` chỉ nhận vai `tester`. Tên model của nó xem bằng `agy models`.
- Không ghi API key vào file này, key nằm trong `.env`.

## 3. Chạy việc thật

Viết `goal.md`. Goal càng cụ thể, kết quả càng đúng, vì không ai hỏi lại bạn:

```markdown
Thêm rate limit cho POST /login: tối đa 5 lần sai trong 15 phút mỗi IP.
Ví dụ: lần sai thứ 6 trả về 429 kèm header Retry-After.
Không làm: khóa tài khoản, CAPTCHA.
```

```powershell
python agentflow.py --repo C:\code\app --goal-file goal.md --test-cmd "python -m pytest -q"
```

- Agent làm trên bản sao từ commit mới nhất (`HEAD`). Hãy commit thay đổi của bạn trước.
- Dự án có virtualenv: dùng đường dẫn đầy đủ với dấu `/`, ví dụ `--test-cmd "C:/code/app/.venv/Scripts/python.exe -m pytest -q"`.
- Dự án Node: thêm `--setup-cmd "npm ci" --test-cmd "npm test"`.
- Trước khi gọi agent, agentflow chạy thử lệnh test một lần trên commit mới nhất. Lệnh hỏng hoặc test cũ đang fail thì dừng luôn, không tốn quota.
- Lệnh test báo lỗi chỉ vì repo chưa có test nào (`npm test` hay gặp): thêm `--allow-failing-baseline`. `pytest` thì không cần.
- Agent không được sửa cấu hình test như `pytest.ini`, `jest.config.js`. Cần đổi thì bạn tự đổi và commit trước.
- Refactor, khi test mới có thể pass ngay từ đầu: thêm `--no-red-check`.
- Dừng giữa chừng: `Ctrl+C` ở cửa sổ `agentflow.py`. Đóng monitor không làm dừng agent.
- Tắt chế độ sleep của máy khi chạy lâu.
- Log, bản sao repo, file tạm và cache nằm trong thư mục `agentflow-data` ở gốc ổ đĩa chứa agentflow, ví dụ `D:\agentflow-data`. Đổi chỗ khác: `$env:AGENTFLOW_HOME = "E:\noi-khac"`, đặt giống nhau ở cả cửa sổ chạy monitor.
- agentflow không bắt đầu khi ổ chứa dữ liệu còn dưới 5 GB hoặc ổ hệ thống còn dưới 2 GB. Đổi ngưỡng bằng `--min-free-data` và `--min-free-system`.

Kết quả nằm ở branch `agentflow/<mã lần chạy>`, không tự merge. Đọc diff rồi mới merge:

```powershell
git merge agentflow/<mã lần chạy>
git worktree remove --force <đường dẫn worktree mà agentflow in ra>
```

## 4. Đọc màn hình

- **Dòng lớn trên cùng:** ai đang làm gì, vòng mấy.
- **Năm làn theo thời gian:** mỗi thanh là một bước. Thanh nhấp nháy đang chạy. Ở làn Chạy test, xanh là pass, đỏ có sọc là fail. Bấm vào thanh bất kỳ để xem lại bước đó.
- **Khung trái:** từng hành động của agent, gồm file đọc, file sửa, lệnh chạy và lỗi quyền.
- **Khung phải:** từng tiêu chí đã đạt hay chưa, kết quả test, code đã đổi, kế hoạch.

| Kết thúc | Nghĩa là | Nên làm |
|---|---|---|
| Đã đạt | Test pass và Claude xác nhận từng tiêu chí | Đọc diff, merge |
| Cần bạn quyết định | Claude thấy kế hoạch hoặc yêu cầu có vấn đề | Đọc nhận xét, sửa `goal.md`, chạy lại |
| Bị kẹt | Một agent không thay đổi gì hai lần liên tiếp | Xem khung trái, thường là lỗi quyền |
| Hết số vòng cho phép | 6 vòng chưa xong | Chia nhỏ goal, hoặc tăng `--max-rounds` |
| Dừng vì lỗi | Hết quota, mất mạng, hết đăng nhập | Xem thông báo, chạy lại |

## 5. Quy tắc mà code đang ép

1. Dev không sửa được file test, tester không sửa được code. Sửa sai chỗ thì bị hoàn tác.
2. Test mới phải fail khi chưa có feature. Test pass sẵn thì bị trả lại.
3. Orchestrator tự chạy test, không tin lời agent.
4. Chỉ được duyệt khi test pass **và** reviewer đánh dấu đạt mọi tiêu chí.
5. Planner và reviewer chỉ có quyền đọc. Dev chỉ được chạy đúng lệnh test.
6. Không agent nào sửa được cấu hình test hoặc tạo file trùng tên công cụ test.
7. Công cụ đọc, ghi file của Claude và DeepSeek chỉ dùng được trong bản sao repo.

Đừng nới các quy tắc này để agent chạy qua. Chúng là lý do kết quả đáng tin.

## 6. Đã kiểm chứng và chưa kiểm chứng

**Đã chạy được, trên Linux:** 15 test tự động; demo với màn hình thật; trọn luồng với Claude Code CLI 2.1.358 thật nối vào server model giả, gồm cả việc chặn lệnh ngoài danh sách và gửi đúng key cho DeepSeek.

**Chưa chạy lần nào:**

- Windows. Code đã viết cho Windows và qua kiểm tra kiểu cho Windows, nhưng bước 1 ở trên là lần chạy thật đầu tiên.
- `agy` thật. Adapter viết theo tài liệu và mới thử với bản giả in ra đúng format đó.
- Model thật của Claude và DeepSeek.

## 7. Rủi ro

- **Code do agent viết chạy trực tiếp trên máy bạn** khi test, với quyền của bạn. Agent bị giới hạn trong bản sao repo, nhưng code mà nó viết thì không: khi test chạy, code đó đọc được cả file `.env`. Claude Code không có sandbox trên Windows thuần. Với repo lạ hoặc goal liên quan đến xóa file, hãy chạy trong WSL 2 hoặc máy ảo.
- **Code được gửi tới Anthropic, Google và DeepSeek.** Không dùng với repo công ty khi chưa được phép.
- **Quota Claude** dùng chung với chat và Claude Code của bạn. Mỗi lần chạy gọi Claude 1 lần để lập kế hoạch và tối đa 6 lần để review, chưa tính lần thử lại.
- **Màn hình chỉ mở trên máy bạn** (`127.0.0.1`) và chỉ đọc. Log có thể chứa nội dung code, nằm ở `D:\agentflow-data\runs` (xem mục 3).

## 8. Lỗi thường gặp

| Thông báo | Cách xử lý |
|---|---|
| `claude is not on PATH` | Mở PowerShell mới. Nếu vẫn lỗi, chạy lại lệnh cài |
| `is a batch shim` | Đang dùng bản cài qua npm. Cài bản native ở bước 2 |
| `authentication required` | Chạy `agy` hoặc `claude` một lần để đăng nhập lại |
| `replied, but did not do the task` | Agent bị từ chối quyền ghi file. Xem dòng lỗi in ngay phía trên |
| `python` mở Microsoft Store | Cài Python bằng `winget install Python.Python.3.13` |
| `Not started: C: has ... GB free` | Dọn bớt ổ được nêu tên, hoặc đổi ngưỡng bằng tùy chọn ghi trong thông báo |
| `Port 8765 is not available` | `python monitor.py --port 8766` |

## 9. Giao cho Claude Code trên máy

Nếu bước nào lỗi, mở `claude` trong thư mục này và dán:

```text
Đọc HANDOFF.md rồi giúp tôi chạy được agentflow trên máy Windows này.
Làm lần lượt mục 1 và 2, dừng ở bước đầu tiên bị lỗi, tìm nguyên nhân và sửa.
Giữ nguyên các quy tắc ở mục 5. Mỗi lần sửa phải thêm test và chạy python -m pytest -q.
Khi đọc hoặc in biến môi trường, không hiển thị API key.
Nếu output thật của agy khác format mà AntigravityAgent đang đọc, lưu một mẫu làm test rồi sửa adapter.
```

Mã nguồn nằm trong thư mục `agentflow/`, test trong `tests/`. Muốn sửa hoặc thêm chức năng, xem bảng trong `docs/DEVELOPMENT.md`.

Việc nên làm tiếp, theo thứ tự:

1. Tiếp tục từ chỗ dừng khi hết quota. Hiện phải chạy lại từ đầu.
2. Chạy phần test trong container.
3. So với baseline chỉ dùng một mình Claude Code trên cùng các goal. `events.jsonl` đã ghi thời gian, số vòng và token từng bước.
