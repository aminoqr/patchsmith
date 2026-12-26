"""Start the task's container and make sure it is always removed.

Three exits have to be covered:
* a normal return or an exception: `remove()` runs from a `finally`;
* SIGTERM from the grader: the CLI turns it into an exception, so the same
  `finally` runs (the grader waits 10 s before SIGKILL; removal takes ~1 s);
* SIGKILL, which no code can catch: every container carries the owner's PID
  as a label, and the next run removes containers whose owner is dead.
"""
import os
import re
import subprocess
import uuid
from typing import Callable, List, Optional

LABEL = "patchsmith"
PID_LABEL = "patchsmith.pid"
PULL_TIMEOUT = 1800

Runner = Callable[..., subprocess.CompletedProcess]


class ContainerError(Exception):
    """Docker could not give us a container for the task."""


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class TaskContainer:
    """One container for one task, idempotent to remove."""

    def __init__(self, image: str, task_id: str, *, docker: str = "docker", runner: Runner = subprocess.run):
        self.image = image
        self.task_id = task_id
        self.docker = docker
        self._run = runner
        self.id: Optional[str] = None

    def _docker(self, *args: str, timeout: float = 120) -> subprocess.CompletedProcess:
        try:
            return self._run([self.docker, *args], capture_output=True, text=True, timeout=timeout)
        except FileNotFoundError as exc:
            raise ContainerError("the docker command was not found; is Docker installed?") from exc
        except subprocess.TimeoutExpired as exc:
            raise ContainerError(f"docker {args[0]} did not finish within {timeout} s") from exc

    def start(self) -> str:
        """Remove orphans, pull the image if missing, start a container, return its id."""
        self.remove_orphans()
        if self._docker("image", "inspect", self.image).returncode != 0:
            pulled = self._docker("pull", self.image, timeout=PULL_TIMEOUT)
            if pulled.returncode != 0:
                raise ContainerError(f"could not pull {self.image}: {pulled.stderr.strip()[-300:]}")
        safe_id = re.sub(r"[^a-zA-Z0-9_.-]", "-", self.task_id)[:60]
        name = f"patchsmith-{safe_id}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        started = self._docker(
            # No network: the fix has to come from the model, not from the internet.
            "run", "-d", "--network", "none", "--name", name,
            "--label", f"{LABEL}=1", "--label", f"{PID_LABEL}={os.getpid()}",
            self.image, "tail", "-f", "/dev/null",
        )
        if started.returncode != 0:
            raise ContainerError(f"could not start {self.image}: {started.stderr.strip()[-300:]}")
        self.id = started.stdout.strip()
        return self.id

    def remove(self) -> None:
        """Force-remove our container. Safe to call twice or before start()."""
        if self.id is None:
            return
        try:
            self._docker("rm", "-f", self.id, timeout=30)
        except ContainerError:
            pass
        self.id = None

    def remove_orphans(self) -> List[str]:
        """Remove labelled containers whose owning process no longer exists."""
        listed = self._docker(
            "ps", "-a", "--filter", f"label={LABEL}=1",
            "--format", "{{.ID}} {{.Label \"" + PID_LABEL + "\"}}",
        )
        removed = []
        for line in listed.stdout.splitlines():
            container, _, pid = line.strip().partition(" ")
            if not container:
                continue
            if pid.isdigit() and _pid_alive(int(pid)) and int(pid) != os.getpid():
                continue  # another live agent owns it
            self._docker("rm", "-f", container, timeout=30)
            removed.append(container)
        return removed

    def __enter__(self) -> "TaskContainer":
        self.start()
        return self

    def __exit__(self, *exc_info) -> None:
        self.remove()
