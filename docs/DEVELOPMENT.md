# Sửa và thêm chức năng

Kiến trúc và lý do thiết kế: [spec/02-architecture.md](spec/02-architecture.md). File này chỉ trả lời "muốn sửa X thì mở file nào".

## Muốn làm gì, sửa ở đâu

| Việc | Sửa ở |
|---|---|
| Đổi nội dung prompt hoặc dạng câu trả lời | `agentflow/prompts.py` |
| Đổi agent cho một vai | `agentflow/agents/registry.py` |
| Thêm một agent mới | Thêm một file trong `agentflow/agents/` có hàm `run` theo `base.py`, rồi chọn nó ở `registry.py`. Muốn có màu riêng thì thêm vào `TONE` trong `labels.js` và một class trong `style.css` |
| Đổi luật chuyển bước, điều kiện dừng | `agentflow/core/flow.py`, hàm `_develop` |
| Thêm một bước vào lần chạy | `agentflow/core/flow.py`, viết một hàm và gọi trong `_phases`. Vai mới thì thêm vào `ROLES` trong `labels.js` |
| Đổi luật ai được sửa file nào | `agentflow/core/workspace.py`, hàm `owns` |
| Đổi mẫu nhận diện file test | `DEFAULT_TEST_GLOBS` trong `agentflow/config.py` |
| Đổi cách chạy test | `agentflow/core/gate.py` |
| Đổi nơi lưu dữ liệu | `agentflow/paths.py`. `check.py` và `demo.py` còn tự tạo thư mục tạm, sẽ chuyển về đây khi làm STO-2 |
| Thêm tùy chọn dòng lệnh | `agentflow/cli.py`, và `Config` trong `config.py` nếu Flow cần tới |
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

Môi trường nằm trong `.venv` trên ổ D. Test dùng thư mục tạm của hệ thống, nên chuyển nó sang ổ D trước, trong cùng cửa sổ PowerShell:

```powershell
New-Item -ItemType Directory -Force D:\tmp | Out-Null; $env:TEMP = $env:TMP = "D:\tmp"
```

```powershell
.venv\Scripts\python -m pytest -q
```

| File test | Kiểm tra |
|---|---|
| `test_flow.py` | Luật chuyển bước, quyền sở hữu file |
| `test_agents.py` | Đọc output của từng CLI |
| `test_monitor.py` | Server và một lần chạy demo trọn vẹn |
| `test_layers.py` | Ranh giới giữa các tầng |
