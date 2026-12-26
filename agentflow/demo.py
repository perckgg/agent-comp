"""Play one scripted run, so you can see the monitor before connecting any account. Free, about a minute.

    python monitor.py     # terminal 1
    python demo.py        # terminal 2
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agentflow.agents.base import Emit
from agentflow.config import Config
from agentflow.console import utf8_console
from agentflow.core.flow import Flow
from agentflow.core.preflight import PreflightError
from agentflow.paths import new_folder

GOAL = "Viết hàm parse_duration(text) đổi chuỗi như '1h30m' thành số giây, báo ValueError khi chuỗi sai."
PLAN = {
    "summary": "Thêm module duration.py với một hàm thuần, không phụ thuộc thư viện ngoài.",
    "interfaces": ["duration.parse_duration(text: str) -> int, raise ValueError"],
    "acceptance_criteria": [
        "'90s' trả về 90, '2m' trả về 120, '1h' trả về 3600",
        "Ghép nhiều đơn vị: '1h30m' trả về 5400",
        "Chuỗi rỗng, thiếu đơn vị hoặc đơn vị lạ thì raise ValueError",
        "Đơn vị lặp lại như '1h1h' thì raise ValueError",
    ],
    "steps": ["Viết regex tách từng cặp số và đơn vị", "Kiểm tra toàn chuỗi được khớp hết", "Cộng dồn số giây"],
    "out_of_scope": ["Số thập phân", "Số âm"],
}
TESTS = '''import pytest
from duration import parse_duration


@pytest.mark.parametrize("text,seconds", [("90s", 90), ("2m", 120), ("1h", 3600), ("1h30m", 5400)])
def test_valid(text, seconds):
    assert parse_duration(text) == seconds


@pytest.mark.parametrize("text", ["", "10", "5x"])
def test_invalid(text):
    with pytest.raises(ValueError):
        parse_duration(text)
'''
TESTS_2 = TESTS.replace('["", "10", "5x"]', '["", "10", "5x", "1h1h"]')
CODE_1 = '''import re

UNITS = {"h": 3600, "m": 60, "s": 1}


def parse_duration(text: str) -> int:
    return sum(int(n) * UNITS[u] for n, u in re.findall(r"(\\d+)([hms])", text))
'''
CODE_2 = '''import re

UNITS = {"h": 3600, "m": 60, "s": 1}


def parse_duration(text: str) -> int:
    if not re.fullmatch(r"(\\d+[hms])+", text):
        raise ValueError(f"invalid duration: {text!r}")
    return sum(int(n) * UNITS[u] for n, u in re.findall(r"(\\d+)([hms])", text))
'''
CODE_3 = CODE_2.replace(
    '    return sum(int(n) * UNITS[u] for n, u in re.findall(r"(\\d+)([hms])", text))\n',
    '''    pairs = re.findall(r"(\\d+)([hms])", text)
    if len({unit for _, unit in pairs}) != len(pairs):
        raise ValueError(f"repeated unit: {text!r}")
    return sum(int(n) * UNITS[unit] for n, unit in pairs)
''',
)

Step = tuple[list[tuple[str, str]], dict[str, str], dict[str, Any]]


class Actor:
    model = effort = None
    note = ""

    def __init__(self, name: str, pace: float, *steps: Step) -> None:
        self.name, self.pace, self.steps = name, pace, list(steps)

    def run(self, prompt: str, cwd: Path, schema: dict[str, Any] | None, emit: Emit) -> dict[str, Any]:
        lines, files, reply = self.steps.pop(0)
        for kind, text in lines:
            time.sleep(self.pace)
            emit(kind, text)
        for name, text in files.items():
            path = cwd / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8")
        time.sleep(self.pace)
        return dict(reply)


def review(verdict: str, met: list[bool], *issues: str) -> dict[str, Any]:
    why = {True: "Có test và code xử lý đúng.", False: "Chưa có test, code cũng chưa chặn."}
    return {"verdict": verdict, "issues": list(issues),
            "criteria": [{"number": i, "met": m, "why": why[m]} for i, m in enumerate(met, 1)]}


def build(repo: Path, pace: float) -> Flow:
    tool: Callable[[str], tuple[str, str]] = lambda text: ("tool", text)
    done = {"text": "Xong."}
    planner = Actor("Claude", pace, ([tool("Glob  **/*.py"), tool("Read  README.md"), (
        "text", "Repo còn trống, nên tôi đặt hàm vào một module riêng và ghi rõ các trường hợp lỗi để hai bên tự làm.")], {}, PLAN))
    tester = Actor(
        "Antigravity", pace,
        ([tool("view_file  .agentflow/plan.md"), ("text", "Tôi viết test tham số hóa cho nhóm hợp lệ và nhóm lỗi."),
          tool("write_to_file  tests/test_duration.py")], {"tests/test_duration.py": TESTS}, done),
        ([tool("view_file  .agentflow/feedback.md"), tool("replace_file_content  tests/test_duration.py")],
         {"tests/test_duration.py": TESTS_2}, done))
    dev = Actor(
        "DeepSeek", pace,
        ([tool("Read  .agentflow/plan.md"), tool("Read  tests/test_duration.py"), tool("Write  duration.py"),
          ("text", "Regex lấy từng cặp số và đơn vị rồi cộng dồn.")], {"duration.py": CODE_1}, done),
        ([tool("Read  .agentflow/feedback.md"), ("text", "Hàm chưa từ chối chuỗi sai. Tôi thêm bước kiểm tra toàn chuỗi."),
          tool("Edit  duration.py"), tool("Bash  python -m pytest -q")],
         {"duration.py": CODE_2, "tests/test_duration.py": "# dev thử sửa test\n"}, done),
        ([tool("Read  .agentflow/feedback.md"), tool("Edit  duration.py"),
          ("text", "Đơn vị lặp lại giờ báo ValueError.")], {"duration.py": CODE_3}, done))
    reviewer = Actor(
        "Claude", pace,
        ([tool("Read  .agentflow/diff.md"), tool("Read  tests/test_duration.py"),
          ("text", "Test đều pass nhưng tiêu chí 4 chưa được kiểm tra ở đâu cả.")], {},
         review("fix_tests", [True, True, True, False], "tests/test_duration.py: thiếu trường hợp '1h1h' của tiêu chí 4.")),
        ([tool("Read  .agentflow/diff.md"), ("text", "Cả 4 tiêu chí đều có test và code tương ứng.")], {},
         review("approve", [True] * 4)))
    cmd = f'"{sys.executable}" -B -m pytest -q --rootdir . -p no:cacheprovider'
    return Flow(Config(repo, GOAL, cmd, max_rounds=6), planner, tester, dev, reviewer)


def main() -> int:
    utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pace", type=float, default=1.5, help="seconds between actions")
    pace: float = ap.parse_args().pace
    repo = new_folder("demo") / "demo"
    repo.mkdir()
    (repo / "README.md").write_text("demo\n")
    (repo / "conftest.py").write_text("")
    git = ["git", "-c", "user.name=demo", "-c", "user.email=demo@localhost"]
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "init"]):
        subprocess.run([*git, *args], cwd=repo, check=True)
    try:
        result = build(repo, pace).run()
    except PreflightError as exc:
        raise SystemExit(str(exc))
    print(f"\n{result.status} after {result.rounds} round(s)")
    return 0 if result.status == "APPROVED" else 1


if __name__ == "__main__":
    sys.exit(main())
