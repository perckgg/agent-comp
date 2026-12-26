# Spec 1: Tính năng agentflow

Trạng thái: bản nháp, chờ duyệt. Ngày 2026-12-25.
Kiến trúc tương ứng: [02-architecture.md](02-architecture.md).

## 1. Mục tiêu

Người dùng viết một goal. Ba agent tự lập kế hoạch, viết test, viết code và kiểm định cho tới khi goal đạt hoặc cần người quyết định. Kết quả là một branch git để người dùng đọc rồi tự merge.

**Người dùng:** một lập trình viên, chạy trên máy Windows của mình. Từ mốc P1 có thêm các lập trình viên khác, mỗi người dùng máy và tài khoản của họ.

**Thành công khi:**

1. Một goal nhỏ chạy từ đầu tới cuối mà không cần nhập prompt giữa chừng.
2. Khi agentflow báo "Đã đạt", mọi tiêu chí đều có test pass do máy tự chạy.
3. agentflow không tự làm đầy ổ C.

**Không làm:** tự merge hoặc push, chạy nhiều người dùng, chạy trên cloud, thay thế IDE.

## 2. Cách đọc

Mỗi yêu cầu có một mã. Code, test và commit nhắc tới mã này để truy ngược được.

- **Có:** code hiện tại đã làm. Phần điều phối và monitor đã qua test tự động trên Windows. Claude và DeepSeek thật đã qua `--check` ngày 2026-12-25; chưa chạy goal thật nào, và chưa thử `agy`.
- **Một phần:** đã có nhưng còn lỗ hổng, nêu trong cột yêu cầu.
- **Chưa:** phải viết mới.

| Mốc | Kết quả |
|---|---|
| **M1** (xong 2026-12-25) | Test và demo chạy được trên máy này, dữ liệu nằm trên ổ D |
| **M2** | Chọn được agent, model và effort cho từng vai; chạy được goal thật, kết quả đáng tin |
| **M3** | Điều khiển được lần chạy: dừng, chạy tiếp, dọn dẹp, duyệt kế hoạch; model điều phối tùy chọn |
| **P1** | Người khác cài được từ PyPI và chạy bằng tài khoản của họ |
| **M4** | Workspace trên trình duyệt, dùng lại các lệnh của M3 |

Không bắt đầu một mốc khi mốc trước chưa đạt hết yêu cầu của nó.

## 3. Yêu cầu

### 3.1 Dung lượng (STO)

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| STO-1 | Mọi dữ liệu agentflow tạo ra (log, bản sao repo, file tạm, cache) PHẢI nằm trong một thư mục dữ liệu duy nhất. Mặc định là `agentflow-data` ở gốc ổ đĩa chứa agentflow, trên máy này là `D:\agentflow-data`. Đổi được bằng `AGENTFLOW_HOME`. | Có | M1 |
| STO-2 | Agent, lệnh cài đặt, lệnh test, `--check` và demo PHẢI dùng thư mục tạm và cache pip, npm bên trong thư mục dữ liệu. | Có, chưa thử với agent thật | M1 |
| STO-3 | KHI bắt đầu một lần chạy, nếu ổ chứa dữ liệu còn dưới 5 GB hoặc ổ C còn dưới 2 GB, hệ thống PHẢI dừng trước khi gọi agent và nêu rõ ổ nào thiếu. | Có | M1 |
| STO-4 | Các phiên Claude Code do agentflow gọi KHÔNG ĐƯỢC lưu lịch sử phiên vào `~/.claude` trên ổ C. | Có, Claude vẫn tạo một thư mục rỗng mỗi lần chạy | M2 |
| STO-5 | KHI lần chạy kết thúc với "Đã đạt", hệ thống PHẢI xóa bản sao repo, giữ branch và log. Các kết thúc khác giữ bản sao để chạy tiếp. | Chưa: hiện phải xóa tay | M3 |
| STO-6 | Lệnh dọn dẹp PHẢI liệt kê dung lượng từng lần chạy và chỉ xóa những lần người dùng chọn. Không bao giờ xóa branch chưa merge. | Chưa | M3 |

Ngưỡng 5 GB và 2 GB là đề xuất, đổi được bằng `--min-free-data` và `--min-free-system`.

### 3.2 Bắt đầu lần chạy (RUN)

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| RUN-1 | Người dùng truyền goal qua `--goal` hoặc `--goal-file`, cùng repo và lệnh test. | Có | M1 |
| RUN-2 | Agent PHẢI làm trên bản sao từ `HEAD`, không đụng tới thư mục làm việc của người dùng. | Có | M1 |
| RUN-3 | `--check` PHẢI gọi thật từng agent bằng một việc nhỏ và báo PASS hoặc FAIL. | Có | M2 |
| RUN-4 | `--check` PHẢI kiểm tra được các agent còn lại khi một agent chưa cấu hình. | Có | M2 |
| RUN-5 | TRƯỚC khi gọi agent, hệ thống PHẢI chạy lệnh test một lần trên `HEAD`. Nếu lệnh không chạy được hoặc test cũ đang fail, dừng và báo nguyên nhân. Repo chưa có test nào thì được đi tiếp. | Có | M2 |

RUN-5 cần thiết vì hiện nay mọi lỗi của lệnh test đều bị hiểu là "test fail vì thiếu tính năng". Chẳng hạn máy chưa cài `pytest` thì agent vẫn chạy và tốn quota vô ích.

### 3.3 Vòng làm việc của agent (FLOW)

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| FLOW-1 | Planner PHẢI trả về tóm tắt, interface, tiêu chí nghiệm thu, các bước và phần không làm. Có ít nhất một tiêu chí. | Có | M2 |
| FLOW-2 | Tester viết test trước. Test mới PHẢI fail khi chưa có tính năng, trừ khi dùng `--no-red-check`. | Có | M2 |
| FLOW-3 | Dev viết code cho tới khi test pass. Test fail thì quay lại dev kèm log. | Có | M2 |
| FLOW-4 | Reviewer được gọi khi test pass, hoặc ở mỗi lần fail thứ hai liên tiếp để xác định lỗi thuộc test hay code. | Có | M2 |
| FLOW-5 | Hệ thống PHẢI dừng khi: đạt, cần người quyết định, một agent hai lần liên tiếp không đổi gì, hoặc hết số vòng (mặc định 6). | Có | M2 |
| FLOW-6 | KHI một agent lỗi, hệ thống thử lại một lần rồi dừng và giữ nguyên phần đã commit. | Có | M2 |

### 3.4 Độ tin cậy của kết quả (GATE)

Đây là phần làm cho "Đã đạt" có ý nghĩa. Không nới để agent chạy qua.

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| GATE-1 | Chỉ orchestrator quyết định test pass hay fail, bằng cách tự chạy lệnh test. | Có | M1 |
| GATE-2 | Dev sửa file test, hoặc tester sửa code, thì thay đổi đó PHẢI bị hoàn tác và ghi log. | Có | M1 |
| GATE-3 | Chỉ duyệt khi test pass **và** reviewer đánh dấu đạt mọi tiêu chí. | Có | M1 |
| GATE-4 | Dev KHÔNG ĐƯỢC làm test yếu đi qua cấu hình. Thay đổi ở `pytest.ini`, `tox.ini`, `conftest.py`, cấu hình Jest hoặc Vitest, và file che công cụ test như `pytest.py` PHẢI bị hoàn tác, kể cả khi file bị giấu bằng `.gitignore`. Tiến trình test thoát sớm với mã 0 không được tính là pass (với `pytest`). | Có | M2 |
| GATE-5 | Thay đổi ở file vừa chứa cấu hình test vừa chứa thứ dev cần sửa (`pyproject.toml`, `setup.cfg`, `package.json`) PHẢI được nêu riêng cho reviewer và người dùng. Riêng phần cấu hình test bên trong các file đó thì dev không được đổi. | Có | M2 |
| GATE-6 | Quy tắc nhận diện file test PHẢI đúng với cả dự án JavaScript: `*.test.js`, `*.test.jsx`, `*.spec.js`, `*.spec.tsx`, `__tests__/`. | Có | M2 |

### 3.5 An toàn (SEC)

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| SEC-1 | Mỗi agent chỉ nhận thông tin đăng nhập của chính nó. Lệnh test không nhận key nào của nhà cung cấp model. | Có | M1 |
| SEC-2 | API key KHÔNG ĐƯỢC xuất hiện trong log, trên màn hình hoặc trong branch kết quả. | Một phần: không chủ động ghi key, nhưng chưa có bước lọc | M2 |
| SEC-3 | Claude và DeepSeek chỉ đọc và ghi trong bản sao repo. | Một phần: công cụ đọc, ghi của agent đã bị giới hạn, đã thử với Claude và DeepSeek thật. Code mà dev viết vẫn chạy với quyền của bạn khi lệnh test chạy | M2 |
| SEC-4 | Planner và reviewer chỉ có quyền đọc. Dev chỉ chạy được đúng lệnh test. | Có | M2 |
| SEC-5 | Màn hình chỉ nghe trên `127.0.0.1`. Mọi thao tác có tác dụng PHẢI chống được trang web khác gửi lệnh thay người dùng. | Một phần: hiện chỉ có chức năng xem | M4 |

**Rủi ro còn lại, phải ghi trong hướng dẫn:** test chạy code do agent viết, với quyền của người dùng. Giới hạn quyền của agent không thay được sandbox. Repo lạ phải chạy trong máy ảo hoặc WSL 2.

### 3.6 Điều khiển (CTL)

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| CTL-1 | `Ctrl+C` PHẢI dừng agent đang chạy cùng mọi chương trình nó đã khởi động, và ghi trạng thái "Bạn đã dừng". Đóng cửa sổ agentflow cũng KHÔNG ĐƯỢC để lại chương trình nào chạy ngầm. | Có | M1 |
| CTL-2 | `--list` liệt kê các lần chạy: mã, goal, trạng thái, số vòng, dung lượng. | Chưa | M3 |
| CTL-3 | `--resume <mã>` chạy tiếp từ bước hoàn tất gần nhất sau khi hết quota, mất mạng, bị dừng, máy tắt hoặc hết số vòng. Không gọi lại planner nếu đã có kế hoạch. | Chưa | M3 |
| CTL-4 | `--stop <mã>` dừng một lần chạy từ cửa sổ khác, kết quả giống `Ctrl+C`. | Chưa | M3 |
| CTL-5 | `--approve-plan` dừng sau bước kế hoạch để người dùng duyệt hoặc từ chối. Mặc định tắt. | Chưa | M3 |
| CTL-6 | `--clean` dọn dẹp theo STO-6. | Chưa | M3 |

### 3.7 Theo dõi (MON)

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| MON-1 | Màn hình cho thấy agent nào đang làm gì, vòng mấy, và từng bước theo thời gian. | Có | M1 |
| MON-2 | Xem được hành động của agent, tiêu chí, kết quả test, diff và kế hoạch. | Có | M1 |
| MON-3 | Phân biệt được bước chạy lâu với tiến trình đã chết. | Có | M1 |
| MON-4 | Đóng màn hình KHÔNG ĐƯỢC làm dừng agent. | Có | M1 |
| MON-5 | Hiện token từng agent và tổng của lần chạy. | Một phần: đã ghi log, chưa hiện | M3 |

### 3.8 Workspace (WS)

Chi tiết màn hình sẽ viết thành spec riêng sau khi chạy 5 đến 10 goal thật ở M2. Hiện chỉ chốt phạm vi.

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| WS-1 | Một màn hình liệt kê mọi lần chạy, làm nổi những lần đang chờ người dùng. | Một phần: đang là danh sách chọn | M4 |
| WS-2 | Tạo lần chạy mới từ trình duyệt: chọn repo, viết goal, chọn lệnh test, chọn profile và đổi agent, model, effort từng vai. | Chưa | M4 |
| WS-3 | Dừng, chạy tiếp, duyệt kế hoạch và dọn dẹp từ trình duyệt, bằng đúng các lệnh ở mục 3.6. | Chưa | M4 |
| WS-4 | Workspace KHÔNG ĐƯỢC làm được việc gì mà CLI không làm được. | Chưa | M4 |

### 3.9 Vai, model và effort (ROLE)

Có bốn vai: `planner`, `tester`, `dev`, `reviewer`. Mặc định: planner và reviewer là Claude, tester là Antigravity, dev là DeepSeek.

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| ROLE-1 | Với từng vai, người dùng chọn được agent, model và effort. Bỏ trống thì dùng mặc định của CLI tương ứng. | Có | M2 |
| ROLE-2 | Các lựa chọn lưu được thành profile có tên trong một file cấu hình, chọn bằng `--profile`. Đổi nhanh một giá trị cho một lần chạy bằng `--set dev.effort=max`. | Có | M2 |
| ROLE-3 | Effort nhận `low`, `medium`, `high`, `xhigh`, `max`. KHI agent hoặc model không hỗ trợ mức đã chọn, hệ thống PHẢI báo mức thật sự được dùng, không âm thầm đổi. | Có | M2 |
| ROLE-4 | Tên vai, agent hoặc effort sai PHẢI bị từ chối trước khi gọi agent nào. Tên model được kiểm tra bằng `--check`, với mọi tổ hợp agent, model, effort mà profile dùng. | Có | M2 |
| ROLE-5 | Quyền đi theo vai, không theo agent. Đổi agent cho vai `reviewer` vẫn chỉ có quyền đọc, và mọi file mà planner hoặc reviewer lỡ sửa PHẢI bị hoàn tác. | Có | M2 |
| ROLE-6 | KHI `reviewer` hoặc `tester` trùng cả agent lẫn model với `dev`, hệ thống PHẢI cảnh báo rằng kiểm định kém độc lập, nhưng vẫn cho chạy. | Có | M2 |
| ROLE-7 | Người dùng thêm được chỉ dẫn riêng cho từng vai, ví dụ quy ước đặt tên. Chỉ dẫn được nối thêm vào prompt gốc, không thay thế. | Có | M2 |
| ROLE-8 | Log và màn hình PHẢI cho thấy agent, model và effort của từng bước. | Có | M2 |

### 3.10 Orchestrator (ORC)

Orchestrator tùy biến được theo hai cách: chỉnh luật, hoặc giao việc chọn bước cho một model.

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| ORC-1 | Chế độ `rules` là mặc định: chuyển bước theo luật cố định, không gọi thêm model. | Có | M1 |
| ORC-2 | Ở chế độ `rules`, chỉnh được: số vòng tối đa, số lần test fail liên tiếp thì gọi reviewer, số lần không đổi gì thì dừng, số lần thử lại khi agent lỗi. Chờ duyệt kế hoạch theo CTL-5. | Một phần: chỉ chỉnh được số vòng | M2 |
| ORC-3 | Ở chế độ `agent`, một model làm **điều phối viên**: đọc tình hình rồi chọn bước tiếp theo và viết chỉ dẫn cho agent nhận việc. Chọn agent, model, effort cho nó như một vai (ROLE-1). | Chưa | M3 |
| ORC-4 | Điều phối viên chỉ được chọn trong các bước hợp lệ do code đưa ra. Nó KHÔNG ĐƯỢC tự duyệt kết quả, bỏ qua bước test, đổi quyền sửa file hay tăng số vòng. | Chưa | M3 |
| ORC-5 | KHI điều phối viên lỗi hoặc chọn bước không hợp lệ, hệ thống PHẢI dùng luật của chế độ `rules` cho lần đó, ghi log và đi tiếp. | Chưa | M3 |
| ORC-6 | Mỗi quyết định của điều phối viên và lý do PHẢI được ghi log và hiện trên màn hình. | Chưa | M3 |

Các yêu cầu GATE-1 đến GATE-6 không tắt được ở bất kỳ profile hay chế độ nào.

### 3.11 File cấu hình (CFG)

Mọi giá trị dùng lại nhiều lần nằm trong một file `config.toml` ở thư mục dữ liệu.

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| CFG-1 | `--settings` PHẢI tạo file mẫu có chú thích nếu chưa có, không bao giờ ghi đè file đang có, và in ra các giá trị đang dùng. Khi không có file, agentflow chạy bằng mặc định. | Có | M2 |
| CFG-2 | Tên setting hoặc giá trị sai PHẢI bị từ chối trước khi gọi agent, kèm tên setting và cách sửa. | Có | M2 |
| CFG-3 | Với từng agent, chỉnh được model, effort và thời gian chờ mỗi lượt. Claude và Antigravity chỉnh được đường dẫn CLI; DeepSeek chỉnh được địa chỉ API và model phụ. Model của vai thắng model của agent. | Có | M2 |
| CFG-4 | Các tùy chọn của lần chạy đặt được trong file. Cờ trên dòng lệnh luôn thắng. | Có | M2 |
| CFG-5 | Monitor lấy cổng và việc tự mở trình duyệt từ file này. | Có | M2 |
| CFG-6 | File KHÔNG ĐƯỢC chứa API key, và hệ thống KHÔNG ĐƯỢC đọc cấu hình từ repo đích. | Có | M2 |

### 3.12 Phát hành (PUB)

Mục tiêu: một lập trình viên khác cài agentflow bằng một lệnh, xem thử được ngay, rồi chạy bằng tài khoản của chính họ.

**Cài đặt và chạy lần đầu**

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| PUB-1 | Cài được từ PyPI bằng một lệnh, `uv tool install <tên gói>` hoặc `pipx install <tên gói>`, với Python 3.11 trở lên. Gói KHÔNG ĐƯỢC kéo theo thư viện nào khác. | Chưa: `pyproject.toml` chưa có phần đóng gói | P1 |
| PUB-2 | Sau khi cài PHẢI có ba lệnh `agentflow`, `agentflow-monitor`, `agentflow-demo`, chạy được từ mọi thư mục. Cách chạy từ mã nguồn giữ nguyên. Hướng dẫn và thông báo lỗi PHẢI đúng cho cả hai cách. | Chưa: nhiều thông báo ghi cứng `agentflow.py`, `monitor.py`, `HANDOFF.md` | P1 |
| PUB-3 | Demo PHẢI chạy được ngay sau khi cài, chỉ cần có `git`: không tài khoản, không key, không cài thêm. | Một phần: demo còn cần `pytest` | P1 |
| PUB-4 | Bản đã cài PHẢI dùng thư mục dữ liệu mặc định là `agentflow-data` trong thư mục người dùng, và KHÔNG ĐƯỢC ghi vào thư mục cài đặt. Lần đầu tạo thư mục này, hệ thống in ra vị trí, dung lượng trống và cách đổi bằng `AGENTFLOW_HOME`. Chạy từ mã nguồn thì vẫn theo STO-1. | Chưa: hiện sẽ rơi vào gốc ổ đĩa chứa Python | P1 |
| PUB-5 | Bản đã cài đọc key từ file `keys.env` trong thư mục dữ liệu, hoặc từ biến môi trường. File này KHÔNG ĐƯỢC tên là `.env`. | Chưa: hiện tìm `.env` trong thư mục cài đặt | P1 |
| PUB-6 | KHI thiếu `git` hoặc CLI của một agent được chọn, hệ thống PHẢI dừng trước khi gọi agent nào, nêu thứ còn thiếu và cách cài. | Một phần: thiếu CLI thì chỉ báo khi tới lượt agent đó; thiếu `git` thì hiện lỗi Python thô | P1 |
| PUB-7 | Người chỉ có tài khoản Claude PHẢI chạy được bằng một profile có sẵn, kèm cảnh báo của ROLE-6. | Một phần: phải tự đổi từng vai bằng `--set` | P1 |

PUB-5 cấm tên `.env` vì bản sao repo nằm bên trong thư mục dữ liệu. Thư viện như `python-dotenv` có thể tìm ngược lên các thư mục cha, nên app đang được test có thể đọc nhầm key, trái với SEC-1.

**Nội dung công bố**

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| PUB-8 | Gói chỉ chứa package `agentflow`, README và giấy phép. KHÔNG ĐƯỢC chứa key, email cá nhân, log, dữ liệu lần chạy hoặc đường dẫn riêng của máy tác giả. | Chưa | P1 |
| PUB-9 | Repo và gói PHẢI có file `LICENSE`. | Chưa | P1 |
| PUB-10 | README PHẢI có: agentflow làm gì, cần cài và cần tài khoản gì, cách cài, demo, goal đầu tiên, chi phí và quota, dữ liệu nằm ở đâu, cách gỡ sạch, và phần rủi ro ở mục 3.5. | Chưa | P1 |
| PUB-11 | Người không biết tiếng Việt PHẢI dùng được: README, màn hình và file cấu hình mẫu có tiếng Anh. Màn hình đổi được sang tiếng Việt. | Một phần: CLI đã là tiếng Anh; màn hình và file mẫu chỉ có tiếng Việt | P1 |
| PUB-12 | agentflow KHÔNG ĐƯỢC gửi dữ liệu nào về cho tác giả và không tự kiểm tra bản mới. Kết nối ra ngoài chỉ đến từ các CLI agent và từ lệnh của dự án đích. | Có | P1 |

**Phiên bản và quy trình**

| Mã | Yêu cầu | Trạng thái | Mốc |
|---|---|---|---|
| PUB-13 | Số phiên bản khai báo ở đúng một chỗ, xem bằng `agentflow --version` và được ghi vào log mỗi lần chạy. Mỗi bản có mục trong `CHANGELOG.md`. | Chưa | P1 |
| PUB-14 | Bản mới PHẢI đọc được `config.toml` và log của bản cũ. Thay đổi buộc người dùng sửa cấu hình PHẢI có thông báo nêu cách sửa. | Chưa: chưa có test giữ tương thích | P1 |
| PUB-15 | Chỉ công bố hỗ trợ hệ điều hành nào có toàn bộ test pass trên máy chạy tự động, với Python 3.11 và bản Python mới nhất. Windows là bắt buộc. | Chưa | P1 |
| PUB-16 | Chỉ phát hành từ một tag phiên bản. Trước khi đưa lên PyPI, hệ thống PHẢI chạy toàn bộ test, cài thử chính gói đó vào môi trường trống rồi chạy demo. Cần người dùng bấm duyệt, và không lưu mật khẩu hay token PyPI trong repo. | Chưa | P1 |

Bản 0.1.0 chỉ lên PyPI khi mọi yêu cầu của M1, M2, M3 và P1 đều là "Có". Trong đó SEC-2, SEC-3, GATE-4 và RUN-5 không được bỏ qua, vì người khác sẽ chạy agentflow trên repo và máy của họ.

## 4. Kịch bản nghiệm thu

**M1, xem thử:**

1. CHO máy chưa đặt `AGENTFLOW_HOME`, KHI chạy toàn bộ test, THÌ tất cả pass.
2. KHI mở monitor rồi chạy demo, THÌ màn hình tới "Đã đạt sau 4 vòng".
3. Sau hai bước trên, `C:\Users\<tên>\agentflow-runs` không tồn tại và `%TEMP%` không có thư mục mới của agentflow.
4. CHO agent đang chạy và đã khởi động một chương trình con, KHI bấm `Ctrl+C`, THÌ màn hình ghi "Bạn đã dừng" và chương trình con cũng dừng (CTL-1).

**M2, goal thật:**

1. CHO một repo Python nhỏ có test đang pass, KHI chạy một goal ba tiêu chí, THÌ kết thúc ở một trạng thái của FLOW-5 và thư mục làm việc của người dùng không đổi.
2. CHO lệnh test sai tên, KHI chạy, THÌ dừng trước khi gọi agent nào (RUN-5).
3. CHO dev tạo `pytest.py` luôn báo thành công, KHI tới bước test, THÌ file đó đã bị hoàn tác (GATE-4).
4. CHO agent được yêu cầu ghi một file ngoài bản sao repo, THÌ file đó không được tạo (SEC-3).

5. CHO profile đặt `dev.effort = "max"`, KHI chạy với `--set dev.effort=low`, THÌ log của mọi bước dev ghi `low` (ROLE-2, ROLE-8).
6. CHO profile có vai `devv` hoặc effort `cao`, KHI chạy, THÌ dừng ngay với thông báo nêu đúng chỗ sai và các giá trị hợp lệ (ROLE-4).
7. CHO reviewer là một agent cố ghi file, KHI lượt đó xong, THÌ branch kết quả không có file đó (ROLE-5).

**M3, điều khiển:**

1. CHO một lần chạy bị ngắt điện ở vòng 3, KHI chạy `--resume`, THÌ tiếp tục ở vòng 3, không lập lại kế hoạch.
2. KHI chạy `--clean` cho một lần chạy có branch chưa merge, THÌ thư mục bị xóa còn branch vẫn còn.

3. CHO chế độ `agent` và test đang fail, KHI điều phối viên trả lời "duyệt", THÌ câu trả lời bị từ chối và lần chạy đi tiếp theo luật (ORC-4, ORC-5).

**P1, phát hành:**

1. CHO một máy Windows chỉ có `git` và `uv`, KHI cài gói rồi chạy `agentflow-demo`, THÌ kết thúc ở "Đã đạt" mà không phải cài thêm gì (PUB-1, PUB-3).
2. CHO bản đã cài và chưa đặt `AGENTFLOW_HOME`, KHI chạy demo, THÌ thư mục cài đặt không có file dữ liệu nào và màn hình dòng lệnh cho biết dữ liệu nằm ở đâu (PUB-4).
3. CHO `keys.env` có key, và app đích gọi `load_dotenv()`, KHI chạy test, THÌ app không thấy key đó (PUB-5).
4. CHO máy chưa cài `claude`, KHI chạy một goal, THÌ dừng trước khi gọi agent nào và nêu cách cài (PUB-6).
5. KHI liệt kê file trong gói, THÌ chỉ có những thứ PUB-8 cho phép.
6. CHO một test đang fail, KHI đẩy tag phiên bản, THÌ không có gì được đưa lên PyPI (PUB-16).

**M4, workspace:**

1. KHI bấm dừng trên trình duyệt, THÌ kết quả giống hệt `--stop`.
2. KHI một trang web khác gửi lệnh dừng tới `127.0.0.1`, THÌ bị từ chối.

## 5. Quyết định cần bạn chốt

Spec đang dùng phương án đề xuất. Đổi thì sửa các yêu cầu được nêu.

| # | Câu hỏi | Đề xuất | Ảnh hưởng |
|---|---|---|---|
| Q1 | Dữ liệu đặt ở đâu? | `D:\agentflow-data` | STO-1 |
| Q2 | Có dừng chờ duyệt kế hoạch không? | Mặc định không, bật bằng `--approve-plan` | CTL-5 |
| Q3 | Dự án đích đầu tiên dùng ngôn ngữ gì? | Python trước, JavaScript ngay sau | GATE-4, GATE-6 |
| Q4 | Có bắt buộc sandbox cho bước test không? | Chưa ở M1 đến M4, vì Docker và WSL thường tốn nhiều dung lượng | SEC |
| Q5 | "Tùy biến orchestrator" gồm những gì? | Cả hai: chỉnh luật (M2) và giao cho model điều phối (M3). Mặc định vẫn là luật | ORC |
| Q6 | Model điều phối có được quyền duyệt kết quả không? | Không. Nếu được, "Đã đạt" không còn đáng tin | ORC-4 |
| Q7 | Dùng giấy phép nào? | MIT: ngắn, ai cũng được dùng và sửa, chỉ cần giữ tên tác giả | PUB-9 |
| Q8 | Tên gói trên PyPI là gì? | `agentflow` nếu còn trống, nếu không thì `agent-comp` như tên repo. Lệnh vẫn là `agentflow`. Chưa kiểm tra tên nào còn trống | PUB-1 |
| Q9 | Phát hành lúc nào? | Sau M3, trước workspace. Sau M2 thì sớm hơn, nhưng người dùng chưa có cách chạy tiếp khi hết quota và chưa dọn được dữ liệu | Thứ tự mốc |
| Q10 | Ngôn ngữ mặc định cho người dùng mới? | Tiếng Anh, màn hình đổi được sang tiếng Việt | PUB-11 |
| Q11 | Hỗ trợ hệ điều hành nào ở bản đầu? | Windows bắt buộc; Linux và macOS nếu test tự động pass | PUB-15 |
