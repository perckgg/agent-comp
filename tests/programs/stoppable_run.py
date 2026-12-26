"""One run that hangs until it is stopped: stoppable_run.py <repo> <folder> agent|gate obeys|ignores"""
import sys
from pathlib import Path

TESTS = Path(__file__).parents[1]
sys.path[:0] = [str(TESTS), str(TESTS.parent)]

from agentflow.agents.claude_code import ClaudeCodeAgent  # noqa: E402
from agentflow.config import Config  # noqa: E402
from agentflow.core.flow import Flow  # noqa: E402
from agentflow.process import clean_env  # noqa: E402
from helpers import GOOD_TEST, PLAN, Script, write  # noqa: E402

if __name__ == "__main__":
    repo, folder, where, mode = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
    hang = (sys.executable, str(TESTS / "programs" / "hang.py"), folder, mode)
    test_cmd = " ".join(f'"{a}"' for a in (hang if where == "gate" else (sys.executable, "-c", "raise SystemExit(1)")))
    flow = Flow(
        Config(repo, "add()", test_cmd, min_free_data=0, min_free_system=0,
               allow_failing_baseline=True),
        Script("p", lambda _cwd: PLAN), Script("t", write(tests__test_calc=GOOD_TEST)),
        ClaudeCodeAgent("d", [], [], clean_env(), command=hang), Script("r"),
    )
    print("RESULT", flow.run().status, flush=True)
