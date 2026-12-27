"""The nine SWE-bench tools, as plain methods over an executor.

The MCP server (`mcp_tools_swebench.py`) is a thin wrapper around this class.
Keeping the logic here means it is tested as ordinary Python, and every output
format the prompt relies on (`N: line`, `/abs/path:line content`) lives in one file.

Every method returns text, including on failure ("Error: ..."). A tool that
raised would abort the rest of the model's code block, and a block often calls
several tools; one bad path should not throw away the other results.
"""
import fnmatch
import posixpath
import re
import shlex
from typing import List, Optional, Tuple

from patchsmith.swebench.executor import CONTAINER_ROOT, CommandResult

MAX_READ_LINES = 250
MAX_LINE_CHARS = 400
MAX_LIST_ENTRIES = 200
MAX_MATCHES = 80
SCAN_LIMIT = 2000
COMMAND_TIMEOUT = 120
MAX_COMMAND_TIMEOUT = 600
TEST_TIMEOUT = 600
OUTPUT_CHARS = 6000
EVAL_SCRIPT_PATH = "/tmp/patchsmith_eval.sh"
TEST_OUTPUT_START = ">>>>> Start Test Output"
TEST_OUTPUT_END = ">>>>> End Test Output"
WARNING_LINE = re.compile(r"\b\w*Warning: ")
#: pytest "== 3 passed in 1s ==", Django "Ran 12 tests" / "OK" / "FAILED (errors=1)",
#: sympy "tests finished: 44 passed, 1 exceptions, in 2.1 seconds".
SUMMARY_LINE = re.compile(
    r"tests finished:|\b\d+ (passed|failed|errors?)\b|^Ran \d+ tests? in|^OK\b|^FAILED \(|no tests ran"
)
#: pytest "FAILED a.py::t", Django "ERROR: test_x (m.C)", sympy "test_x E" / "test_x F",
#: and the last line of a traceback ("NameError: name 'x' is not defined").
FAILED_TEST = re.compile(r"^(FAILED|ERROR) |^(FAIL|ERROR): |^\w+ [EF]$|^\w*(Error|Exception): ")


class ToolError(Exception):
    """A problem worth telling the model about, in one sentence."""


def clip(text: str, limit: int) -> str:
    """Keep the start and the end of a long text; say how much was dropped."""
    if len(text) <= limit:
        return text
    head = limit * 2 // 3
    tail = limit - head
    return f"{text[:head]}\n[... {len(text) - limit} characters omitted ...]\n{text[-tail:]}"


def _line(content: str) -> str:
    content = content.rstrip("\n")
    if len(content) > MAX_LINE_CHARS:
        return content[:MAX_LINE_CHARS] + " [...]"
    return content


def _decode(data: bytes) -> str:
    return data.decode("utf-8", errors="surrogateescape")


def _encode(text: str) -> bytes:
    return text.encode("utf-8", errors="surrogateescape")


def _line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


class Toolbox:
    """The tools for one repository, behind one executor."""

    def __init__(self, executor, eval_script: str = ""):
        self.executor = executor
        self.root = executor.root.rstrip("/") or "/"
        self.prefixes = (self.root, *getattr(executor, "aliases", ()), CONTAINER_ROOT)
        self.eval_script = eval_script

    # ----- paths -------------------------------------------------------

    def resolve(self, path: Optional[str]) -> str:
        """Map `/testbed/x`, `<root>/x` or `x` to an absolute path in the repo.

        Anything that would leave the repository is refused: a task
        must not touch anything else, and a `..` slip is the usual way.
        """
        raw = posixpath.normpath((path or ".").strip() or ".")
        for prefix in self.prefixes:
            if raw == prefix:
                raw = "."
                break
            if raw.startswith(prefix + "/"):
                raw = raw[len(prefix) + 1:]
                break
        else:
            if raw.startswith("/"):
                raise ToolError(f"{path} is outside the repository ({self.root})")
        resolved = posixpath.normpath(posixpath.join(self.root, raw))
        if resolved != self.root and not resolved.startswith(self.root + "/"):
            raise ToolError(f"{path} is outside the repository ({self.root})")
        return resolved

    def _read_text(self, path: str) -> str:
        try:
            return _decode(self.executor.read_bytes(path))
        except IsADirectoryError:
            raise ToolError(f"{path} is a directory; use list_files('{path}')") from None
        except FileNotFoundError:
            raise ToolError(f"{path} does not exist") from None

    def _run(self, command: str, timeout: float = COMMAND_TIMEOUT, workdir: Optional[str] = None) -> CommandResult:
        return self.executor.run(command, workdir=workdir or self.root, timeout=timeout)

    # ----- file system tools --------------------------------------------

    def read_file(self, filepath: str, start_line: Optional[int] = None, end_line: Optional[int] = None) -> str:
        """`N: line` for each line, like `cat -n`, capped at MAX_READ_LINES."""
        try:
            path = self.resolve(filepath)
            lines = self._read_text(path).splitlines()
        except ToolError as exc:
            return f"Error: {exc}"
        total = len(lines)
        if total == 0:
            return f"({path} is empty)"
        start = max(1, int(start_line or 1))
        if start > total:
            return f"Error: {path} has only {total} lines (asked to start at line {start})"
        last = total if end_line is None else min(total, int(end_line))
        if last < start:
            return f"Error: end_line {end_line} is before start_line {start}"
        capped = min(last, start + MAX_READ_LINES - 1)
        body = "\n".join(f"{number}: {_line(lines[number - 1])}" for number in range(start, capped + 1))
        if capped < last or (end_line is None and capped < total):
            body += f"\n[showing lines {start}-{capped} of {total}; pass start_line/end_line to read more]"
        return body

    def edit_file(self, filepath: str, old_str: str, new_str: str) -> str:
        """Replace exactly one occurrence of `old_str`. Python files must still parse."""
        try:
            path = self.resolve(filepath)
        except ToolError as exc:
            return f"Error: {exc}"
        try:
            text = self._read_text(path)
        except ToolError:
            if old_str == "":
                return self._create(path, new_str)
            return f"Error: {path} does not exist. To create a file, call edit_file with old_str=''."
        if old_str == "":
            return f"Error: old_str is empty but {path} already exists; give the exact text to replace"

        count = text.count(old_str)
        if count == 0:
            return "Error: " + self._not_found_hint(path, text, old_str)
        if count > 1:
            lines = self._occurrence_lines(text, old_str)
            return (
                f"Error: old_str occurs {count} times in {path} (lines {', '.join(map(str, lines))}). "
                "Include more surrounding lines so it matches exactly once."
            )

        updated = text.replace(old_str, new_str, 1)
        problem = self._syntax_problem(path, text, updated)
        if problem:
            return f"Error: edit NOT applied, it would break {path}: {problem}"
        self.executor.write_bytes(path, _encode(updated))

        first = _line_of(text, text.index(old_str))
        last = first + max(0, new_str.count("\n"))
        context = self.read_file(path, max(1, first - 2), last + 2)
        return f"Edited {path} (lines {first}-{last} changed). Now:\n{context}"

    def _create(self, path: str, content: str) -> str:
        if path.endswith(".py"):
            problem = self._syntax_problem(path, "", content)
            if problem:
                return f"Error: file NOT created, the content is not valid Python: {problem}"
        self.executor.write_bytes(path, _encode(content))
        return f"Created {path} ({content.count(chr(10)) + 1} lines)"

    @staticmethod
    def _occurrence_lines(text: str, needle: str) -> List[int]:
        found, start = [], 0
        while True:
            index = text.find(needle, start)
            if index < 0:
                return found
            found.append(_line_of(text, index))
            start = index + 1

    @staticmethod
    def _not_found_hint(path: str, text: str, old_str: str) -> str:
        message = f"old_str was not found in {path}. It must match exactly, including indentation."
        first = next((line.strip() for line in old_str.splitlines() if line.strip()), "")
        if first:
            for number, line in enumerate(text.splitlines(), 1):
                if line.strip() == first:
                    return message + f" Its first line appears at line {number}; read_file around it and copy the text exactly."
        return message + " Use read_file to copy the exact text."

    @staticmethod
    def _syntax_problem(path: str, before: str, after: str) -> Optional[str]:
        """A message if the edit makes a valid Python file invalid, else None.

        The file is compiled before and after: a file that already failed to
        compile here (newer syntax than this interpreter) is not blamed on the edit.
        """
        if not path.endswith(".py"):
            return None
        try:
            compile(after, path, "exec", dont_inherit=True)
            return None
        except SyntaxError as exc:
            if before:
                try:
                    compile(before, path, "exec", dont_inherit=True)
                except SyntaxError:
                    return None
            lines = after.splitlines()
            number = exc.lineno or 1
            around = "\n".join(
                f"{n}: {_line(lines[n - 1])}" for n in range(max(1, number - 2), min(len(lines), number + 2) + 1)
            )
            return f"{type(exc).__name__} at line {number}: {exc.msg}\n{around}"

    def list_files(self, directory: str = ".", pattern: str = "*") -> str:
        """Files under `directory` (recursive) whose name, or path, matches `pattern`."""
        try:
            base = self.resolve(directory)
        except ToolError as exc:
            return f"Error: {exc}"
        result = self._run(
            f"find {shlex.quote(base)} -type f -not -path '*/.git/*' -not -path '*/__pycache__/*' "
            f"-not -name '*.pyc' 2>/dev/null | sort | head -n {SCAN_LIMIT}"
        )
        if result.exit_code != 0 and not result.stdout:
            return f"Error: {base} is not a directory"
        pattern = pattern or "*"
        matches = [
            path for path in result.stdout.splitlines()
            if fnmatch.fnmatch(posixpath.basename(path), pattern)
            or fnmatch.fnmatch(posixpath.relpath(path, base), pattern)
        ]
        if not matches:
            return f"No files matching '{pattern}' under {base}"
        shown = matches[:MAX_LIST_ENTRIES]
        if len(matches) > MAX_LIST_ENTRIES:
            shown.append(f"[{len(matches)} files match; showing {MAX_LIST_ENTRIES}. Narrow the directory or pattern]")
        return "\n".join(shown)

    # ----- code search tools ---------------------------------------------

    def search_code(self, pattern: str, file_pattern: str = "*") -> str:
        """grep -E over the repo, as `/abs/path:line content`."""
        if not pattern:
            return "Error: pattern is empty"
        matches, note = self._grep(pattern, file_pattern or "*")
        if not matches:
            return f"No matches for '{pattern}'" + (f" in {file_pattern} files" if file_pattern not in ("", "*") else "") + note
        return self._format_matches(matches, note)

    def search_function_or_class_definition_in_code(self, name: str) -> str:
        """Where `def name` or `class name` is written, in the search_code format."""
        symbol = (name or "").strip().split(".")[-1]
        if not symbol.isidentifier():
            return f"Error: '{name}' is not a valid Python name"
        regex = rf"^[[:space:]]*(async[[:space:]]+)?(def|class)[[:space:]]+{symbol}[[:space:]]*[(:]"
        matches, note = self._grep(regex, "*.py", extended=True)
        if not matches:
            return f"No definition of '{symbol}' found. Try search_code('{symbol}')."
        return self._format_matches(matches, note)

    def find_references(self, name: str, filepath: Optional[str] = None, line: Optional[int] = None) -> str:
        """Every whole-word use of `name` in Python files (the definition itself excluded)."""
        symbol = (name or "").strip().split(".")[-1]
        if not symbol.isidentifier():
            return f"Error: '{name}' is not a valid Python name"
        notes = []
        site: Optional[Tuple[str, int]] = None
        if filepath and line:
            try:
                path = self.resolve(filepath)
                lines = self._read_text(path).splitlines()
                site = (path, int(line))
                if not (1 <= int(line) <= len(lines)) or not re.search(rf"\b{re.escape(symbol)}\b", lines[int(line) - 1]):
                    notes.append(f"note: '{symbol}' does not appear on line {line} of {path}")
            except ToolError as exc:
                notes.append(f"note: {exc}")
        matches, note = self._grep(symbol, "*.py", whole_word=True, fixed=True)
        definition = re.compile(rf"^\s*(async\s+)?(def|class)\s+{re.escape(symbol)}\b")
        uses = [
            (path, number, content) for path, number, content in matches
            if (path, number) != site and not definition.match(content)
        ]
        if not uses:
            return "\n".join([f"No references to '{symbol}' found", *notes])
        return "\n".join([self._format_matches(uses, note), *notes])

    def _grep(self, pattern: str, file_pattern: str, *, extended: bool = True,
              whole_word: bool = False, fixed: bool = False) -> Tuple[List[Tuple[str, int, str]], str]:
        flags = "-rnI --exclude-dir=.git --exclude-dir=__pycache__"
        if whole_word:
            flags += " -w"
        flags += " -F" if fixed else (" -E" if extended else "")
        path_filter = None
        if file_pattern and file_pattern != "*":
            if "/" in file_pattern:
                path_filter = file_pattern
            else:
                flags += f" --include={shlex.quote(file_pattern)}"
        command = f"grep {flags} -e {shlex.quote(pattern)} {shlex.quote(self.root)} 2>&1 | head -n {SCAN_LIMIT}"
        result = self._run(command)
        note = ""
        if any(line.startswith("grep:") and ("Unmatched" in line or "Invalid" in line or "Trailing" in line)
               for line in result.stdout.splitlines()[:3]):
            # Not a valid regex: search for the literal text instead of failing.
            command = command.replace(" -E ", " -F ", 1)
            result = self._run(command)
            note = "\n(note: the pattern is not a valid regex, so it was searched as plain text)"
        matches = []
        for raw in result.stdout.splitlines():
            path, sep, rest = raw.partition(":")
            number, sep2, content = rest.partition(":")
            if not (sep and sep2 and number.isdigit()):
                continue
            if path_filter and not fnmatch.fnmatch(posixpath.relpath(path, self.root), path_filter):
                continue
            matches.append((path, int(number), content))
        if len(result.stdout.splitlines()) >= SCAN_LIMIT:
            note += f"\n(note: stopped scanning after {SCAN_LIMIT} matches)"
        return matches, note

    @staticmethod
    def _format_matches(matches: List[Tuple[str, int, str]], note: str = "") -> str:
        shown = [f"{path}:{number} {_line(content).strip()}" for path, number, content in matches[:MAX_MATCHES]]
        if len(matches) > MAX_MATCHES:
            shown.append(f"[{len(matches)} matches; showing the first {MAX_MATCHES}. Narrow the pattern]")
        return "\n".join(shown) + note

    # ----- execution tools -----------------------------------------------

    def run_tests(self) -> str:
        """Run the task's evaluation script and summarize the result."""
        if self.eval_script:
            self.executor.write_bytes(EVAL_SCRIPT_PATH, _encode(self.eval_script))
            # 2>&1: the script runs under `set -x`, so its markers go to stderr
            # while the tests write to stdout. One stream keeps them in order.
            result = self._run(f"bash {EVAL_SCRIPT_PATH} 2>&1", timeout=TEST_TIMEOUT, workdir=self.root)
        else:
            # Isolated tool tests set only TESTBED_PATH: fall back to pytest.
            result = self._run("python -m pytest -q -x 2>&1", timeout=TEST_TIMEOUT)
        output = result.stdout + ("\n" + result.stderr if result.stderr.strip() else "")
        return summarize_tests(output, result.exit_code, result.timed_out)

    def get_patch(self) -> str:
        """`git -c core.fileMode=false diff`: every change made to tracked files."""
        result = self._run("git -c core.fileMode=false diff")
        if result.exit_code != 0:
            return f"Error: git diff failed: {result.stderr.strip()}"
        return result.stdout

    def run_command(self, command: str, workdir: Optional[str] = None, timeout: int = COMMAND_TIMEOUT) -> str:
        """Run a shell command; report exit code, stdout and stderr."""
        if not (command or "").strip():
            return "Error: command is empty"
        try:
            scratch = workdir in ("/tmp",) or (workdir or "").startswith("/tmp/")
            where = workdir if scratch else self.resolve(workdir) if workdir else self.root
        except ToolError as exc:
            return f"Error: {exc}"
        seconds = max(1, min(int(timeout or COMMAND_TIMEOUT), MAX_COMMAND_TIMEOUT))
        result = self.executor.run(command, workdir=where, timeout=seconds)
        parts = [f"exit_code: {result.exit_code}" + (f" (timed out after {seconds} s)" if result.timed_out else "")]
        parts.append("stdout:\n" + (clip(result.stdout, OUTPUT_CHARS).rstrip() or "(empty)"))
        if result.stderr.strip():
            parts.append("stderr:\n" + clip(result.stderr, OUTPUT_CHARS // 2).rstrip())
        return "\n".join(parts)


def summarize_tests(output: str, exit_code: int, timed_out: bool = False) -> str:
    """The part of a test run a model can act on: the verdict, the failures, the tail.

    SWE-bench eval scripts print setup noise (git, pip) before the tests, so
    only the section between the harness markers is kept when present. The
    script's exit code is meaningless (its last command is a `git checkout`),
    so the verdict comes from the runner's own summary line: pytest, Django's
    unittest runner and sympy's `bin/test` each print one.
    """
    start = output.find(TEST_OUTPUT_START)
    end = output.find(TEST_OUTPUT_END)
    if start >= 0:
        output = output[start + len(TEST_OUTPUT_START): end if end > start else None]
    lines = _without_warnings(output.splitlines())
    verdicts = [line.strip() for line in lines if SUMMARY_LINE.search(line.strip())]
    failures = [line.strip() for line in lines if FAILED_TEST.search(line)][:25]
    if timed_out:
        verdict = "timed out"
    elif verdicts:
        verdict = verdicts[-1].strip("= ")
    else:
        verdict = f"exit code {exit_code} (no test summary line found)"
    parts = [f"Test run finished: {verdict}"]
    if failures:
        parts.append("Failing tests and errors:\n" + "\n".join(_line(f) for f in failures))
    parts.append("Last lines of the output:\n" + clip("\n".join(lines[-50:]), OUTPUT_CHARS))
    return "\n".join(parts)


def _without_warnings(raw: List[str]) -> List[str]:
    """Drop blank lines and Python warnings (plus the source line printed under each)."""
    kept, after_warning = [], False
    for line in raw:
        if WARNING_LINE.search(line):
            after_warning = True
            continue
        if after_warning and line.startswith("  "):
            after_warning = False
            continue
        after_warning = False
        if line.strip():
            kept.append(line.rstrip())
    return kept
