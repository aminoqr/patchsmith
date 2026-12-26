"""The task container's lifecycle, against a fake `docker` command."""
import os
import subprocess

import pytest

from patchsmith.swebench.container import LABEL, PID_LABEL, ContainerError, TaskContainer


class FakeDocker:
    """Answers docker CLI calls from a script and records them."""

    def __init__(self, *, image_present=True, listing="", run_fails=False):
        self.calls = []
        self.image_present = image_present
        self.listing = listing
        self.run_fails = run_fails

    def __call__(self, argv, **_kwargs):
        self.calls.append(argv[1:])
        verb = argv[1]
        if verb == "image":
            return subprocess.CompletedProcess(argv, 0 if self.image_present else 1, "", "")
        if verb == "ps":
            return subprocess.CompletedProcess(argv, 0, self.listing, "")
        if verb == "run":
            if self.run_fails:
                return subprocess.CompletedProcess(argv, 125, "", "Error response from daemon: no space")
            return subprocess.CompletedProcess(argv, 0, "abc123\n", "")
        return subprocess.CompletedProcess(argv, 0, "", "")

    def verbs(self):
        return [call[0] for call in self.calls]


def test_start_labels_the_container_with_its_owner():
    docker = FakeDocker()
    container = TaskContainer("img:latest", "sympy__sympy-1", runner=docker)

    assert container.start() == "abc123"
    run = next(call for call in docker.calls if call[0] == "run")
    assert run[run.index("--network") + 1] == "none"
    assert f"{LABEL}=1" in run and f"{PID_LABEL}={os.getpid()}" in run
    assert run[-3:] == ["img:latest", "tail", "-f"] or run[-4:] == ["img:latest", "tail", "-f", "/dev/null"]
    assert "pull" not in docker.verbs()


def test_a_missing_image_is_pulled_first():
    docker = FakeDocker(image_present=False)
    TaskContainer("img:latest", "t", runner=docker).start()
    assert docker.verbs().index("pull") < docker.verbs().index("run")


def test_remove_is_idempotent_and_safe_before_start():
    docker = FakeDocker()
    container = TaskContainer("img", "t", runner=docker)
    container.remove()
    container.start()
    container.remove()
    container.remove()
    assert docker.verbs().count("rm") == 1


def test_context_manager_removes_on_error():
    docker = FakeDocker()
    with pytest.raises(RuntimeError):
        with TaskContainer("img", "t", runner=docker):
            raise RuntimeError("the agent crashed")
    assert ["rm", "-f", "abc123"] in docker.calls


def test_orphans_of_dead_owners_are_removed_and_live_ones_kept():
    dead_pid = 2 ** 22 + 12345          # above the default pid_max: never alive
    listing = f"dead1 {dead_pid}\nlive1 1\nnolabel \n"
    docker = FakeDocker(listing=listing)
    removed = TaskContainer("img", "t", runner=docker).remove_orphans()
    assert removed == ["dead1", "nolabel"]
    assert ["rm", "-f", "live1"] not in docker.calls


def test_a_failed_start_raises_a_readable_error():
    with pytest.raises(ContainerError, match="no space"):
        TaskContainer("img", "t", runner=FakeDocker(run_fails=True)).start()
