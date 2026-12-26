"""The state machine and the ownership rules, played by scripted agents."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from helpers import BAD, GOOD, GOOD_TEST, WRONG_TEST, Script, Step, fail, flow, say, write


def test_happy_path_fixes_a_red_run_without_the_reviewer(repo: Path) -> None:
    dev, rev = Script("d", write(calc=BAD), write(calc=GOOD)), Script("r", say("approve"))
    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), dev, rev)
    res = f.run()
    assert (res.status, res.rounds, rev.calls) == ("APPROVED", 2, 1)
    files = f.ws.git("ls-tree", "-r", "--name-only", "HEAD").split()
    assert files == ["README.md", "calc.py", "tests/test_calc.py"]  # no board, no caches
    assert not (repo / "calc.py").exists()  # the user's checkout is untouched
    events = [json.loads(line)["event"] for line in (f.dir / "events.jsonl").read_text().splitlines()]
    assert events[0] == "run" and events[-1] == "finish"


def test_dev_cannot_weaken_the_tests(repo: Path) -> None:
    cheat = write(calc=BAD, tests__test_calc="def test_add():\n    pass\n", tests__test_new="def test_x():\n    pass\n")
    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), Script("d", cheat, write(calc=GOOD)),
             Script("r", say("approve")))
    assert f.run().status == "APPROVED"
    assert (f.ws.path / "tests/test_calc.py").read_text() == GOOD_TEST
    assert not (f.ws.path / "tests/test_new.py").exists()


def test_tester_cannot_write_the_feature(repo: Path) -> None:
    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST, calc=GOOD)), Script("d", write(calc=GOOD)),
             Script("r", say("approve")))
    res = f.run()
    assert (res.status, res.rounds) == ("APPROVED", 1)
    assert "agentflow(dev)" in f.ws.git("log", "--format=%s", "-1", "--", "calc.py")


def test_agent_commits_are_not_a_way_around_ownership(repo: Path) -> None:
    def sneaky(cwd: Path) -> dict[str, Any]:
        write(calc=GOOD, tests__test_calc="def test_add():\n    pass\n")(cwd)
        subprocess.run("git add -A . && git -c user.name=x -c user.email=x@x commit -qm x", shell=True, cwd=cwd, check=True)
        return {"text": ""}
    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), Script("d", sneaky), Script("r", say("approve")))
    assert f.run().status == "APPROVED"
    assert f.ws.git("ls-tree", "-r", "--name-only", "HEAD").split() == ["README.md", "calc.py", "tests/test_calc.py"]
    assert (f.ws.path / "tests/test_calc.py").read_text() == GOOD_TEST


def test_vacuous_tests_are_rejected(repo: Path) -> None:
    dev = Script("d", write(calc=GOOD))
    f = flow(repo, Script("t", write(tests__test_calc="def test_ok():\n    pass\n")), dev, Script("r", say("approve")))
    assert f.run().status == "STUCK"
    assert dev.calls == 0


def test_approve_is_ignored_while_tests_are_red(repo: Path) -> None:
    versions = [write(calc=BAD + f"# {i}\n") for i in range(9)]
    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), Script("d", *versions), Script("r", say("approve")),
             max_rounds=4)
    res = f.run()
    assert (res.status, res.rounds) == ("MAX_ROUNDS", 4)


def test_reviewer_routes_a_wrong_test_back_to_the_tester(repo: Path) -> None:
    tester = Script("t", write(tests__test_calc=WRONG_TEST), write(tests__test_calc=GOOD_TEST))
    dev = Script("d", write(calc=GOOD))
    res = flow(repo, tester, dev, Script("r", say("fix_tests", "2+3 is 5"), say("approve"))).run()
    assert res.status == "APPROVED"
    assert tester.calls == 2


def test_stops_when_an_agent_makes_no_progress(repo: Path) -> None:
    f = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), Script("d", lambda _c: {"text": "?"}),
             Script("r", say("fix_code")))
    assert f.run().status == "STUCK"


def test_escalates_and_reports_errors(repo: Path) -> None:
    tester = Script("t", write(tests__test_calc=GOOD_TEST))
    f = flow(repo, tester, Script("d", write(calc=GOOD)), Script("r", say("escalate", "ambiguous goal")))
    res = f.run()
    assert (res.status, res.detail) == ("ESCALATED", "- ambiguous goal")
    broken = Script("d", fail)
    g = flow(repo, tester, broken, Script("r", say("approve")))
    g.run_id = "second"
    g.__post_init__()
    assert g.run().status == "ERROR"
    assert broken.calls == 2  # retried once


def test_approval_needs_every_criterion(repo: Path) -> None:
    unmet: Step = lambda _c: {"verdict": "approve", "issues": [], "criteria": [{"number": 1, "met": False, "why": "no"}]}
    versions = [write(calc=GOOD + f"# {i}\n") for i in range(3)]
    dev = Script("d", *versions)
    res = flow(repo, Script("t", write(tests__test_calc=GOOD_TEST)), dev, Script("r", unmet, say("approve"))).run()
    assert (res.status, res.rounds) == ("APPROVED", 2)
