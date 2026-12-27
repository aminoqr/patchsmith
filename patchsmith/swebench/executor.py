"""Where the SWE-bench tools run their commands: a local folder or a container.

Every tool is written against this small interface (`run`, `read_bytes`,
`write_bytes`), never against Docker directly. That is what lets the same tool
code be unit-tested on a throwaway local git repo and then run unchanged
against `/testbed` inside the task's container.
"""
import os
import shlex
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

#: The repository root inside every SWE-bench image.
CONTAINER_ROOT = "/testbed"

#: SWE-bench images keep the project's interpreter in a conda env called
#: `testbed`. Activating it makes `python` and `pytest` mean the right thing.
CONDA_SETUP = (
    "[ -f /opt/miniconda3/bin/activate ] && "
    ". /opt/miniconda3/bin/activate testbed >/dev/null 2>&1; "
)

#: Exit status `timeout(1)` uses when it had to stop the command.
TIMEOUT_EXIT = 124


@dataclass
class CommandResult:
    stdout: str
    stderr: str
    exit_code: int
    timed_out: bool = False


class ExecutorError(Exception):
    """The executor itself failed (not the command it ran)."""


def _decode(data: Optional[bytes]) -> str:
    return (data or b"").decode("utf-8", errors="replace")


class LocalExecutor:
    """Run commands in a folder on this machine. Used for tests and `TESTBED_PATH`."""

    def __init__(self, root: str):
        resolved = Path(root).expanduser().resolve()
        if not resolved.is_dir():
            raise ExecutorError(f"testbed folder does not exist: {root}")
        self.root = str(resolved)
        # The folder as the caller wrote it (`..`, symlinks): callers use the
        # same spelling in the paths they pass to the tools.
        self.aliases = (os.path.abspath(os.path.expanduser(root)),)

    def run(
        self,
        command: str,
        workdir: Optional[str] = None,
        timeout: float = 120,
        stdin: Optional[bytes] = None,
    ) -> CommandResult:
        # A new session gives the command its own process group, so a timeout
        # kills everything it started, not just the shell.
        process = subprocess.Popen(
            ["bash", "-c", command],
            cwd=workdir or self.root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
        try:
            out, err = process.communicate(input=stdin, timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            out, err = process.communicate()
            return CommandResult(_decode(out), _decode(err), TIMEOUT_EXIT, timed_out=True)
        return CommandResult(_decode(out), _decode(err), process.returncode)

    def read_bytes(self, path: str) -> bytes:
        try:
            return Path(path).read_bytes()
        except FileNotFoundError as exc:
            raise FileNotFoundError(path) from exc
        except IsADirectoryError as exc:
            raise IsADirectoryError(path) from exc

    def write_bytes(self, path: str, data: bytes) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def describe(self) -> str:
        return f"local folder {self.root}"


class DockerExecutor:
    """Run commands inside a running container with `docker exec`.

    Uses the docker CLI rather than the Python SDK: one fewer dependency, and
    the commands in the trace are ones a human can paste into a terminal.
    """

    def __init__(self, container: str, root: str = CONTAINER_ROOT, docker: str = "docker"):
        self.container = container
        self.root = root
        self.docker = docker

    def run(
        self,
        command: str,
        workdir: Optional[str] = None,
        timeout: float = 120,
        stdin: Optional[bytes] = None,
    ) -> CommandResult:
        seconds = max(1, int(timeout))
        # `timeout` runs *inside* the container: killing the docker CLI on the
        # host would leave the command running in there.
        argv = [
            self.docker, "exec", "-i", "-w", workdir or self.root, self.container,
            "timeout", "-k", "5", str(seconds),
            "bash", "-c", CONDA_SETUP + command,
        ]
        try:
            completed = subprocess.run(
                argv, input=stdin or b"", capture_output=True, timeout=seconds + 30
            )
        except subprocess.TimeoutExpired:
            return CommandResult("", f"docker exec did not return within {seconds + 30} s", TIMEOUT_EXIT, True)
        except FileNotFoundError as exc:
            raise ExecutorError("the docker command was not found") from exc
        err = _decode(completed.stderr)
        if completed.returncode in (125, 126) and "Error response from daemon" in err:
            raise ExecutorError(err.strip())
        return CommandResult(
            _decode(completed.stdout),
            err,
            completed.returncode,
            timed_out=completed.returncode == TIMEOUT_EXIT,
        )

    def read_bytes(self, path: str) -> bytes:
        quoted = shlex.quote(path)
        completed = subprocess.run(
            [self.docker, "exec", self.container, "bash", "-c",
             f"if [ -d {quoted} ]; then exit 3; fi; cat -- {quoted}"],
            capture_output=True,
            timeout=60,
        )
        if completed.returncode == 3:
            raise IsADirectoryError(path)
        if completed.returncode != 0:
            raise FileNotFoundError(path)
        return completed.stdout

    def write_bytes(self, path: str, data: bytes) -> None:
        completed = subprocess.run(
            [self.docker, "exec", "-i", self.container, "bash", "-c",
             'mkdir -p "$(dirname "$1")" && cat > "$1"', "_", path],
            input=data,
            capture_output=True,
            timeout=60,
        )
        if completed.returncode != 0:
            raise ExecutorError(f"could not write {path}: {_decode(completed.stderr).strip()}")

    def describe(self) -> str:
        return f"container {self.container[:12]} ({self.root})"
