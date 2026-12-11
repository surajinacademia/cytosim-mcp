"""Launch the stdio server for an external MCP client and record its tool requests."""

import argparse
import json
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    trial = parser.parse_args().trial.resolve()
    trial.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "cytosim_mcp.server", "--runs-dir", str(trial / "runs")]
    # stdout and stderr pass straight through, including native MCP image responses.
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as server:
        with (trial / "requests.jsonl").open("a") as trace, server.stdin as destination:
            for line in sys.stdin.buffer:
                request = json.loads(line)
                if request.get("method") in {"tools/list", "tools/call"}:
                    trace.write(json.dumps(request) + "\n")
                    trace.flush()
                destination.write(line)
                destination.flush()
        return server.wait()


if __name__ == "__main__":
    raise SystemExit(main())
