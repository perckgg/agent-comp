# Sửa và thêm chức năng

Kiến trúc và lý do thiết kế: [spec/02-architecture.md](spec/02-architecture.md). File này chỉ trả lời "muốn sửa X thì mở file nào".

## Muốn làm gì, sửa ở đâu

| Việc | Sửa ở |
|---|---|
| Đổi nội dung prompt hoặc dạng câu trả lời | `agentflow/prompts.py` |
| Đổi agent, model, effort cho một vai | Không cần sửa mã: `--set` hoặc `config.toml`, xem HANDOFF.md mục 2. Mặc định nằm ở `DEFAULT_ROLES` trong `agentflow/config.py` |
| Đổi quyền của một vai | `_permissions` trong `agentflow/agents/registry.py` |
| Thêm một agent mới | Thêm một file trong `agentflow/agents/` có hàm `run` theo `base.py`, rồi thêm vào `PLAYS` và `build_agent` ở `registry.py`. Muốn có màu riêng thì thêm vào `TONE` trong `labels.js` và một class trong `style.css` |
| Đổi luật chuyển bước, điều kiện dừng | `agentflow/core/flow.py`, hàm `_develop` |
| Thêm một bước vào lần chạy | `agentflow/core/flow.py`, viết một hàm và gọi trong `_phases`. Vai mới thì thêm vào `ROLES` trong `labels.js` |
| Đổi luật ai được sửa file nào | `agentflow/core/ownership.py`. Mỗi thay đổi cần một dòng trong `tests/test_guards.py` |
| Đổi mẫu nhận diện file test | `DEFAULT_TEST_GLOBS` trong `agentflow/config.py` |
| Đổi cách chạy test | `agentflow/core/gate.py` |
| Đổi cách dừng agent và tiến trình con | `agentflow/process_tree.py` |
| Đổi nơi lưu dữ liệu, file tạm, cache | `agentflow/paths.py`. Module khác không tự chọn thư mục |
| Thêm điều kiện phải đạt trước khi chạy | `agentflow/core/preflight.py` |
| Thêm tùy chọn dòng lệnh | `agentflow/cli.py`, và `Config` trong `config.py` nếu Flow cần tới |
| Thêm một setting vào `config.toml` | Một trường trong dataclass tương ứng ở `agentflow/settings.py`, và một dòng trong `agentflow/config_template.toml` |
| Thêm một tab trên màn hình | Một mục trong `PANELS` của `agentflow/monitor/static/panels.js` |
| Thêm thông tin lên màn hình | Gọi `self.log("ten_event", ...)` trong `flow.py`, rồi thêm một hàm cùng tên vào `HANDLERS` của `state.js` |
| Thêm một đường API | `do_GET` trong `agentflow/monitor/server.py` |

Ba file `agentflow.py`, `monitor.py`, `demo.py` ở gốc chỉ để khởi động, không viết logic vào đó.

## Ranh giới

- `core` không biết Claude, Antigravity hay DeepSeek, chỉ biết `agents/base.py`.
- `monitor` không import `core`. Hai bên chỉ gặp nhau qua `events.jsonl`.
- `events.jsonl` chỉ được thêm event hoặc trường mới, không đổi nghĩa cái cũ.

`tests/test_layers.py` sẽ fail nếu một file import sai tầng. Cần nới thì sửa bảng `ALLOWED` trong file đó, sau khi cân nhắc.

## Chạy test

Môi trường nằm trong `.venv`. File tạm của test nằm trong `agentflow-data\tests`, không vào ổ C.

```powershell
.venv\Scripts\python -m pytest -q
```

| File test | Kiểm tra |
|---|---|
| `test_flow.py` | Luật chuyển bước, quyền sở hữu file |
| `test_agents.py` | Đọc output của từng CLI |
| `test_roles.py` | Profile, `--set`, model, effort, quyền theo vai (ROLE-1 đến 8) |
| `test_guards.py` | Các kiểu làm test pass giả, thử lệnh test trước (GATE-4 đến 6, RUN-5) |
| `test_settings.py` | `config.toml`: file mẫu, giá trị sai, thứ tự ưu tiên (CFG-1 đến 6) |
| `test_env_file.py` | Đọc key từ `.env`, không để lộ key |
| `test_monitor.py` | Server và một lần chạy demo trọn vẹn |
| `test_storage.py` | Nơi ghi dữ liệu và kiểm tra dung lượng (STO-1, 2, 3) |
| `test_stop.py` | `Ctrl+C`, đóng cửa sổ, không để lại tiến trình chạy ngầm (CTL-1) |
| `test_layers.py` | Ranh giới giữa các tầng, và chỉ `paths.py` được chọn thư mục |
