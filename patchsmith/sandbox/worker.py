"""The sandbox worker: a separate process that runs code on request."""
import contextlib
import json
import os
import resource
import signal

from patchsmith.mcp_client.schema import ToolSpec
from patchsmith.models import SandboxConfig
from patchsmith.sandbox import audit, kernel, tools
from patchsmith.sandbox.errors import ToolError
from patchsmith.sandbox.protocol import decode, encode
from patchsmith.sandbox.runtime import execute, new_namespace, timer_paused


def _limit_memory(megabytes: int) -> None:
    """Ask the operating system to stop this process from using more memory."""
    limit = megabytes * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def _scrub_environment() -> None:
    """Remove every environment variable from this process.

    The worker needs none of them, and the agent's environment holds the API
    keys, which the model's code must never be able to read.
    """
    os.environ.clear()


def _detach_terminal() -> None:
    """Point stdin and stdout at nothing.

    Printed output travels through the pipe. The inherited descriptors belong to
    the agent, and model code could wrap them in a file object.
    """
    nothing = os.open(os.devnull, os.O_RDWR)
    os.dup2(nothing, 0)
    os.dup2(nothing, 1)
    os.close(nothing)


def _make_directories(directories) -> None:
    """Create missing allowed directories where possible.

    The kernel rules name directories that exist when they are set, so one
    created later would stay out of reach until the worker restarts.
    """
    for directory in directories:
        with contextlib.suppress(OSError):
            os.mkdir(directory)


def _control_message(exc: BaseException) -> dict:
    """Describe a SystemExit or KeyboardInterrupt so the controller can re-raise it."""
    code = getattr(exc, "code", None)
    if not (code is None or isinstance(code, (int, str))):
        code = str(code)
    return {"type": "control", "exception": type(exc).__name__, "code": code}


def _make_request(connection):
    """Build the function a tool stub uses to reach the MCP server.

    The worker cannot talk to the server itself (no sockets, no new
    processes), so it asks the controller through the same pipe and blocks
    until the answer arrives. The execution clock is paused meanwhile: a tool
    is a separate security domain and does not spend the sandbox's time.
    """

    def request(method: str, payload: dict) -> str:
        with timer_paused():
            connection.send_bytes(encode({"type": "mcp", "method": method, "payload": payload}))
            reply = decode(connection.recv_bytes())
        if not reply["ok"]:
            raise ToolError(reply["text"])
        return reply["text"]

    return request


def worker_main(connection, config_json: str, mcp_json: str = "") -> None:
    """Serve exec requests on `connection` until told to shut down."""
    # Ctrl+C in the terminal reaches every process in the group. The controller
    # decides what to do about it (it kills this worker), so we ignore it here.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    config = SandboxConfig.model_validate_json(config_json)
    _limit_memory(config.max_memory_mb)
    _scrub_environment()
    _detach_terminal()
    _make_directories(config.allowed_directories)
    kernel.install(config.allowed_directories, audit.library_roots())
    audit.install(config.allowed_directories)
    namespace = new_namespace(config)
    mcp = json.loads(mcp_json) if mcp_json else {}
    if mcp.get("connected"):
        specs = [ToolSpec(**spec) for spec in mcp.get("tools", [])]
        tools.install(namespace, specs, _make_request(connection))

    def send_output(text: str) -> None:
        connection.send_bytes(encode({"type": "stdout", "data": text}))

    while True:
        try:
            message = decode(connection.recv_bytes())
        except EOFError:
            break
        if message["type"] == "shutdown":
            break
        try:
            result = execute(
                message["code"],
                namespace,
                config.max_execution_time_seconds,
                on_output=send_output,
            )
        except (SystemExit, KeyboardInterrupt) as exc:
            connection.send_bytes(encode(_control_message(exc)))
            continue
        connection.send_bytes(
            encode({
                "type": "result",
                "error": result.error,
                "value": result.value,
                "final_answer": result.final_answer,
            })
        )
