"""Start the three local demo services after database setup and the Next.js build."""

import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "apps/web"


def main():
    node = shutil.which("node")
    if not node or not (WEB / ".next/BUILD_ID").exists():
        sys.exit("Install Node.js and run npm ci and npm run build inside apps/web first.")
    processes = []
    try:
        for application, port, extra in [
            ("twiggy_mcp.main:create_app", "8000", ["--factory"]),
            ("twiggy_genie.main:app", "8001", []),
        ]:
            processes.append(
                subprocess.Popen(
                    [sys.executable, "-m", "uvicorn", application, "--port", port, *extra],
                    cwd=ROOT,
                )
            )
        processes.append(
            subprocess.Popen(
                [node, "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "3000"],
                cwd=WEB,
            )
        )
        while all(process.poll() is None for process in processes):
            time.sleep(0.5)
        sys.exit("One demo service stopped. See the service output above.")
    except KeyboardInterrupt:
        pass
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            process.wait()


if __name__ == "__main__":
    main()
