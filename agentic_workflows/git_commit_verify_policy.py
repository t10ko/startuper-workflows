"""Policy for intermediate `--no-verify` / `-n` checkpoint commits and final-commit verification.

Shared leaf module used by:
- `agentic_workflows/git_write_guard.py` (blocks final `--no-verify`/`-n` commits and `SKIP=`/`core.hooksPath` bypasses)
- `agentic_workflows/git_push_authorization.py` (refuses pushing a branch whose tip is an unverified checkpoint commit)
- `agentic_workflows/implement_run/merge.py` (refuses merging a task whose final commit is an unverified checkpoint)
"""

from __future__ import annotations

from pathlib import PurePosixPath

from agentic_workflows.shell_command_parsing import ASSIGNMENT_PATTERN, SHELL_KEYWORDS

CHECKPOINT_COMMIT_PREFIXES = ("wip:", "test(red):", "worktree-acquire:")

# `git commit` options that consume a separate following value token when not
# written in attached (`-mfoo` / `--message=foo`) form.
_COMMIT_OPTIONS_WITH_VALUES = frozenset(
    {
        "-C",
        "-F",
        "-c",
        "-m",
        "-t",
        "-u",
        "--author",
        "--cleanup",
        "--date",
        "--file",
        "--fixup",
        "--message",
        "--pathspec-from-file",
        "--reedit-message",
        "--reuse-message",
        "--squash",
        "--template",
        "--trailer",
        "--untracked-files",
    }
)

_BYPASS_ENV_NAMES = frozenset({"SKIP", "PRE_COMMIT_ALLOW_NO_CONFIG"})

NO_VERIFY_COMMIT_BLOCK_MESSAGE = (
    "Blocked: git commit with --no-verify or -n (or SKIP=/core.hooksPath hook "
    "bypasses) is only allowed for intermediate checkpoint commits in a linked "
    "worktree whose -m message starts with 'wip:' or 'test(red):'. Run your "
    "final commit without --no-verify so commit-gate checks run "
    "(see .agents/rules/block-git-mutations.md)."
)


def is_checkpoint_commit_subject(subject: str) -> bool:
    """True when `subject` marks an intentional intermediate checkpoint commit
    (`wip`, `wip: ...`, `test(red): ...`, or `worktree-acquire: ...`)."""
    first_line = subject.splitlines()[0].strip().lower() if subject else ""
    if not first_line:
        return False
    if first_line == "wip" or first_line.startswith(("wip:", "wip(", "wip ")):
        return True
    if first_line.startswith(("test(red):", "test(red) ")):
        return True
    return first_line.startswith("worktree-acquire:")


def commit_carries_no_verify(args: list[str]) -> bool:
    """True when `git commit` `args` carry `--no-verify` or short flag `-n`."""
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--":
            break
        if arg == "--no-verify":
            return True
        if arg in _COMMIT_OPTIONS_WITH_VALUES:
            index += 2
            continue
        if arg.startswith("--"):
            index += 1
            continue
        if arg.startswith("-") and len(arg) > 1:
            flags = arg[1:]
            # If `m`, `F`, `C`, `c`, or `t` appears in a short cluster,
            # anything after it in the same argument is its attached value, not flags.
            value_flag_pos = min(
                (flags.index(ch) for ch in ("m", "F", "C", "c", "t") if ch in flags),
                default=len(flags),
            )
            active_flags = flags[: value_flag_pos + 1]
            if "n" in active_flags:
                return True
            if value_flag_pos < len(flags) and value_flag_pos == len(flags) - 1:
                index += 2
                continue
        index += 1
    return False


def extract_commit_subject(args: list[str]) -> str | None:
    """Return the first `-m`/`--message` value from `git commit` `args`, or None."""
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--":
            break
        if arg in ("-m", "--message"):
            return args[index + 1] if index + 1 < len(args) else None
        if arg.startswith("--message="):
            return arg.removeprefix("--message=")
        if arg in _COMMIT_OPTIONS_WITH_VALUES:
            index += 2
            continue
        if arg.startswith("-") and not arg.startswith("--") and len(arg) > 1:
            flags = arg[1:]
            if "m" in flags:
                m_pos = flags.index("m")
                attached = flags[m_pos + 1 :]
                if attached:
                    return attached
                return args[index + 1] if index + 1 < len(args) else None
            if any(ch in flags for ch in ("F", "C", "c", "t")):
                pos = min(flags.index(ch) for ch in ("F", "C", "c", "t") if ch in flags)
                if pos == len(flags) - 1:
                    index += 2
                    continue
        index += 1
    return None


def segment_bypasses_commit_hooks(tokens: list[str]) -> bool:
    """True when `tokens` sets `SKIP=`/`PRE_COMMIT_ALLOW_NO_CONFIG=` in the
    command's environment or passes `-c core.hooksPath=...` to `git`."""
    index = 0
    while index < len(tokens):
        word = tokens[index]
        name = PurePosixPath(word).name
        if word in SHELL_KEYWORDS or name == "env":
            index += 1
            continue
        if ASSIGNMENT_PATTERN.match(word):
            var_name, _, _ = word.partition("=")
            if var_name in _BYPASS_ENV_NAMES:
                return True
            index += 1
            continue
        if name == "git":
            index += 1
            break
        index += 1

    # Inspect top-level git options between `git` and the subcommand (`commit`).
    while index < len(tokens):
        word = tokens[index]
        if not word.startswith("-"):
            break
        if word == "-c" and index + 1 < len(tokens):
            if tokens[index + 1].strip().lower().startswith("core.hookspath"):
                return True
            index += 2
            continue
        if word.lower().startswith("-ccore.hookspath") or word.lower().startswith(
            "--config-env=core.hookspath"
        ):
            return True
        if word in (
            "-C",
            "--config-env",
            "--exec-path",
            "--git-dir",
            "--namespace",
            "--super-prefix",
            "--work-tree",
        ):
            index += 2
            continue
        index += 1
    return False


def commit_no_verify_is_dangerous(
    tokens: list[str], args: list[str], *, acts_on_linked_worktree: bool
) -> bool:
    """True when a `git commit` segment attempts an unauthorized hook bypass."""
    if segment_bypasses_commit_hooks(tokens):
        return True
    if not commit_carries_no_verify(args):
        return False
    if not acts_on_linked_worktree:
        return True
    subject = extract_commit_subject(args)
    return subject is None or not is_checkpoint_commit_subject(subject)
