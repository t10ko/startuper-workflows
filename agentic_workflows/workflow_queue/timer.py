"""A per-user launchd alarm clock reopens the Desktop parent; it reads no usage."""

from __future__ import annotations

import hashlib
import os
import plistlib
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol


class Driver(Protocol):
    def clock(self) -> datetime: ...
    def install(self, parent: str) -> None: ...
    def open(self, parent: str) -> None: ...
    def remove(self, parent: str) -> None: ...


def binary(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise ValueError(f"Missing executable for the workflow alarm: {name}")
    return path


def label(root: Path, parent: str) -> str:
    return (
        "com.agentic-workflows.workflow."
        + hashlib.sha256(f"{root}/{parent}".encode()).hexdigest()[:24]
    )


def launch_agent(
    root: Path, parent: str, python_bin: Path, path: str
) -> dict[str, object]:
    return {
        "Label": label(root, parent),
        "ProgramArguments": [
            str(python_bin),
            "-B",
            ".agents/scripts/orchestrate.py",
            "wake",
            "--parent",
            parent,
        ],
        "EnvironmentVariables": {"PATH": path},
        "WorkingDirectory": str(root),
        "RunAtLoad": True,
        "StartInterval": 60,
    }


class DesktopTimer:
    def __init__(self, root: Path) -> None:
        self.root = root

    def clock(self) -> datetime:
        return datetime.now(UTC)

    def agent(self, parent: str) -> Path:
        return (
            Path.home() / "Library/LaunchAgents" / f"{label(self.root, parent)}.plist"
        )

    def install(self, parent: str) -> None:
        if sys.platform != "darwin":
            raise ValueError("Detached orchestration requires a macOS launchd host")
        agent = self.agent(parent)
        agent.parent.mkdir(exist_ok=True, parents=True)
        python_bin = Path(binary("python3"))
        git_bin = Path(binary("git"))
        path = os.pathsep.join(
            dict.fromkeys(
                [str(python_bin.parent), str(git_bin.parent)]
                + ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]
            )
        )
        content = plistlib.dumps(launch_agent(self.root, parent, python_bin, path))
        if agent.exists() and agent.read_bytes() != content:
            raise ValueError(f"A different LaunchAgent owns {agent}")
        if not agent.exists():
            with agent.open("xb") as stream:
                stream.write(content)
        domain = f"gui/{os.getuid()}"
        if subprocess.run(
            ["/bin/launchctl", "print", f"{domain}/{agent.stem}"],
            capture_output=True,
            check=False,
        ).returncode:
            subprocess.run(
                ["/bin/launchctl", "bootstrap", domain, str(agent)], check=True
            )

    def open(self, parent: str) -> None:
        if not re.fullmatch(r"local_[A-Za-z0-9-]{1,64}", parent):
            raise ValueError("Invalid native Desktop session ID")
        subprocess.run(
            [
                "/usr/bin/open",
                "-g",
                "-a",
                "Claude",
                f"claude://code/continue?session={parent}",
            ],
            check=True,
        )

    def remove(self, parent: str) -> None:
        agent = self.agent(parent)
        if agent.exists():
            service = f"gui/{os.getuid()}/{agent.stem}"
            if (
                subprocess.run(
                    ["/bin/launchctl", "print", service],
                    capture_output=True,
                    check=False,
                ).returncode
                == 0
            ):
                subprocess.run(["/bin/launchctl", "bootout", service], check=True)
            agent.unlink()
