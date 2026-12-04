from __future__ import annotations

from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Literal, NamedTuple

from agentic_workflows.git_checkout_resolution import (
    cwd_is_linked_worktree,
    enclosing_checkout_root,
    is_agent_owned_worktree,
    read_head,
)
from agentic_workflows.git_commit_verify_policy import (
    NO_VERIFY_COMMIT_BLOCK_MESSAGE,
    commit_no_verify_is_dangerous,
)
from agentic_workflows.git_push_authorization import (
    DEFAULT_BRANCH,
    FORCE_DELETABLE_BRANCH_PREFIXES,
    push_denial_reason,
)
from agentic_workflows.git_state_scope import WORKTREE_LOCAL_SUBCOMMANDS, scope_denial_for
from agentic_workflows.shell_command_parsing import (
    is_control_token,
    strip_shell_wrappers,
    tokenize,
)

GIT_OPTIONS_WITH_VALUES = {
    "-C",
    "-c",
    "--config-env",
    "--exec-path",
    "--git-dir",
    "--namespace",
    "--super-prefix",
    "--work-tree",
}
READ_ONLY_REMOTE_ACTIONS = {"get-url", "show"}
FORCE_FLAGS = {"-f", "--force"}
GIT_LOCATION_OPTIONS = {"-C", "--git-dir", "--work-tree"}

# The only top-level git option that changes the process working directory, and
# so the only one a relative path operand resolves against. `--git-dir` and
# `--work-tree` name locations without ever chdir-ing.
GIT_CHDIR_OPTIONS = frozenset({"-C"})

# `git worktree` actions whose <path> operand decides authorization.
WORKTREE_PATH_ACTIONS = frozenset({"add", "remove"})

# The only `git worktree add` options carrying a separate value token, per
# `git worktree add -h`; attached forms (`-bfoo`) are skipped as flags anyway.
WORKTREE_OPTIONS_WITH_VALUES = frozenset({"-b", "-B", "--reason"})

# The four plumbing commands that write objects or move refs directly:
# `commit-tree` + `update-ref` lands a commit and repoints a branch without
# `git commit` ever running, defeating the commit block in every tier.
PLUMBING_SUBCOMMANDS = frozenset({"commit-tree", "hash-object", "mktree", "update-ref"})


def _short_flags_contain(args: list[str], letters: str) -> bool:
    """True if any short-option token (single dash, not '--') in args contains
    any of the given letters, whether alone or bundled with other short flags."""
    return any(
        arg.startswith("-")
        and not arg.startswith("--")
        and len(arg) > 1
        and any(letter in arg[1:] for letter in letters)
        for arg in args
    )


# The last resort of `_segment_is_dangerous_git`: blocked unless an earlier
# step allowed the invocation. `config` and `send-pack` survive every
# relaxation; `checkout`/`switch`/`update-index` are relaxed in an agent-owned
# worktree; `bisect` is UNVERIFIED, relaxed nowhere. All six must stay listed.
DEFAULT_BLOCKED_GIT_SUBCOMMANDS = {
    "bisect",
    "checkout",
    "config",
    "send-pack",
    "switch",
    "update-index",
}

# Derived, never re-stated: exactly git_state_scope's WORKTREE_LOCAL members.
AGENT_WORKTREE_RELAXED_SUBCOMMANDS = WORKTREE_LOCAL_SUBCOMMANDS


def is_git_dangerous_command(
    command: str,
    cwd: Path | None = None,
    *,
    rev_parse_head: Callable[[Path], str | None] | None = None,
    sha_resolves: Callable[[Path, str], bool] | None = None,
) -> bool:
    """Return True when a shell command contains a dangerous git invocation."""

    return (
        find_dangerous_git_segment(
            command, cwd, rev_parse_head=rev_parse_head, sha_resolves=sha_resolves
        )
        is not None
    )


SegmentRefusalKind = Literal["matched", "unparseable", "unevaluable"]


class SegmentRefusal(NamedTuple):
    """A refusal and its reason kind. `segment` is the joined dangerous tokens
    for "matched"; otherwise nothing was judged and it carries the raw command."""

    kind: SegmentRefusalKind
    segment: str


def find_dangerous_git_segment(
    command: str,
    cwd: Path | None = None,
    *,
    rev_parse_head: Callable[[Path], str | None] | None = None,
    sha_resolves: Callable[[Path, str], bool] | None = None,
) -> SegmentRefusal | None:
    """Return the first dangerous git command segment within a shell command,
    or None. The refusal names WHY: a matched pattern, a tokenize that could
    not resolve, or tokenized input evaluation could not judge."""

    try:
        segments = _iter_shell_segments_with_joiners(command)
    except ValueError:
        return SegmentRefusal("unparseable", command)

    try:
        tokens = _first_dangerous_segment_tokens(
            segments, cwd, rev_parse_head, sha_resolves
        )
    except ValueError:
        return SegmentRefusal("unevaluable", command)

    if tokens is None:
        return None
    return SegmentRefusal("matched", " ".join(tokens))


def build_git_danger_block_message(
    command: str,
    cwd: Path | None = None,
    *,
    rev_parse_head: Callable[[Path], str | None] | None = None,
    sha_resolves: Callable[[Path, str], bool] | None = None,
) -> str | None:
    """Return a user-facing block reason for dangerous git commands. A blocked
    `push` returns its push-specific denial reason, a dangerous declared member
    names its classification's denial (`scope_denial_for`), an untokenizable
    command the parse-failure reason; every other blocked subcommand the
    generic message.

    A raw `git worktree add` against an agent-owned target is denied
    unconditionally and pointed at the acquire script: an unledgerized
    worktree is un-attributable state that fail-stops every other live run's
    invariant verify, so no capacity input can authorize it — the acquire
    script owns creation and ledgerizes what it creates."""

    try:
        segments = _iter_shell_segments_with_joiners(command)
    except ValueError as parse_error:
        return _unparseable_block_message(str(parse_error))

    try:
        tokens = _first_dangerous_segment_tokens(
            segments, cwd, rev_parse_head, sha_resolves
        )
    except ValueError:
        return _generic_block_message(command)

    if tokens is None:
        return _capacity_only_denial(segments, cwd)

    git_command = _extract_git_command(tokens)
    if git_command is not None and git_command[0].lower() == "push":
        return push_denial_reason(
            git_command[1],
            _effective_checkout_location(
                tokens, _guaranteed_cwd(segments, tokens, cwd)
            ),
            rev_parse_head,
            sha_resolves,
        )

    if git_command is not None and git_command[0].lower() in PLUMBING_SUBCOMMANDS:
        return _plumbing_block_message(git_command[0].lower())

    if git_command is not None and git_command[0].lower() == "commit":
        location = _guaranteed_cwd(segments, tokens, cwd)
        if commit_no_verify_is_dangerous(
            tokens,
            git_command[1],
            acts_on_linked_worktree=_acts_on_a_linked_worktree(tokens, location),
        ):
            return NO_VERIFY_COMMIT_BLOCK_MESSAGE

    if git_command is not None:
        subcommand = git_command[0].lower()
        denial = scope_denial_for(subcommand, git_command[1])
        checker = SUBCOMMAND_DANGER_CHECKS.get(subcommand)
        if denial is not None and (
            (checker is not None and checker(git_command[1]))
            or (checker is None and subcommand in DEFAULT_BLOCKED_GIT_SUBCOMMANDS)
        ):
            return denial

    return _generic_block_message(" ".join(tokens))


def _first_dangerous_segment_tokens(
    segments: list[tuple[list[str], str]],
    cwd: Path | None,
    rev_parse_head: Callable[[Path], str | None] | None,
    sha_resolves: Callable[[Path, str], bool] | None,
) -> list[str] | None:
    """Tokens of the first dangerous git segment, or None when none is
    dangerous. Each git segment is judged at the directory the shell is
    guaranteed to be in when IT runs."""

    for segment_tokens, _joiner in segments:
        if _segment_is_dangerous_git(
            segment_tokens,
            _guaranteed_cwd(segments, segment_tokens, cwd),
            rev_parse_head=rev_parse_head,
            sha_resolves=sha_resolves,
        ):
            return segment_tokens
    return None


def _generic_block_message(blocked_segment: str) -> str:
    return (
        "Blocked dangerous git command. Most git operations are allowed; only "
        "a specific set of destructive or irreversible patterns is blocked "
        "from agent sessions (see .agents/rules/block-git-mutations.md). "
        f"Blocked segment: {blocked_segment}"
    )


def _plumbing_block_message(subcommand: str) -> str:
    return (
        f"Blocked: git {subcommand} writes objects or moves refs directly, so "
        "it lands commits and repoints branches without the `git commit` block "
        "ever running. Use the ordinary porcelain commands instead "
        "(see .agents/rules/block-git-mutations.md)."
    )


# The complete set of `ValueError` messages `shlex.read_token` raises; neither
# carries any input text.
PARSE_FAILURE_REASONS = {
    "No closing quotation": "a quote is opened and never closed",
    "No escaped character": "the command ends in a trailing backslash",
}

UNRECOGNIZED_PARSE_FAILURE = "its quoting could not be resolved"


def _unparseable_block_message(parse_error: str) -> str:
    """The refusal for a command tokenization could not resolve. The command is
    never echoed — arbitrary shell text can carry a credential."""

    reason = PARSE_FAILURE_REASONS.get(parse_error, UNRECOGNIZED_PARSE_FAILURE)
    return (
        f"Blocked: this command could not be parsed — {reason}. This is not a "
        "git prohibition and no git rule was consulted: the guard tokenizes a "
        "command before inspecting it, and refuses rather than guess when it "
        "cannot. Its text is not echoed back here. Workaround: if the command "
        "invokes no git operation, write its body to a file with the "
        "file-writing tool and run that file, instead of embedding it inline "
        "— an apostrophe left unpaired outside a heredoc body is enough to "
        "reach this."
    )


def _iter_shell_segments_with_joiners(
    command: str,
) -> list[tuple[list[str], str]]:
    """Tokenized `(segment_tokens, joiner)` pairs in order."""

    tokens = tokenize(command)

    pairs: list[tuple[list[str], str]] = []
    current: list[str] = []
    joiner = ""

    for token in tokens:
        if is_control_token(token):
            if current:
                pairs.append((current, joiner))
                current = []
                joiner = token
            continue
        current.append(token)

    if current:
        pairs.append((current, joiner))

    return pairs


def _iter_shell_segments(command: str) -> list[list[str]]:
    return [tokens for tokens, _ in _iter_shell_segments_with_joiners(command)]


def _action_is_unreadable(args: list[str]) -> bool:
    """True when a quoted empty argument sits where a caller reads the action."""
    return bool(args) and args[0] == ""


def _stash_is_dangerous(args: list[str]) -> bool:
    if _action_is_unreadable(args):
        return True
    return scope_denial_for("stash", args) is not None


def _first_path_operand(args: list[str]) -> str | None:
    """The first non-option token in `args`, skipping the value of any option
    in WORKTREE_OPTIONS_WITH_VALUES."""
    index = 0
    while index < len(args):
        token = args[index]
        if not token.startswith("-"):
            return token
        index += 2 if token in WORKTREE_OPTIONS_WITH_VALUES else 1
    return None


def _resolve_against(base: Path | None, target: Path) -> Path | None:
    """`target` made absolute against `base`."""
    if target.is_absolute():
        return target
    return None if base is None else base / target


def _chdir_base(tokens: list[str], cwd: Path | None) -> Path | None:
    """The directory git resolves a relative path operand against (via `-C`)."""
    command_tokens = strip_shell_wrappers(tokens)
    if not _head_is_git(command_tokens):
        return cwd

    base = cwd
    index = 1
    while index < len(command_tokens):
        option = command_tokens[index]
        if not option.startswith("-"):
            break
        if option in GIT_CHDIR_OPTIONS and index + 1 < len(command_tokens):
            base = _resolve_against(base, Path(command_tokens[index + 1]))
            index += 2
            continue
        if option in GIT_OPTIONS_WITH_VALUES and index + 1 < len(command_tokens):
            index += 2
            continue
        index += 1

    return base


def _worktree_path_operand(
    action_args: list[str], tokens: list[str], cwd: Path | None
) -> Path | None:
    """The `<path>` operand of `git worktree add`/`remove` as an absolute path,
    or None when it cannot be established."""
    operand = _first_path_operand(action_args)
    if operand is None:
        return None
    candidate = Path(operand)
    if candidate.is_absolute():
        return candidate
    return _resolve_against(_chdir_base(tokens, cwd), candidate)


def _worktree_is_dangerous(
    args: list[str], tokens: list[str], cwd: Path | None
) -> bool:
    """`add` and `remove --force` are permitted only against an agent-owned
    target. Non-force `remove` stays unrestricted; every other action is
    unchanged. Fails closed on an undeterminable path operand."""
    if _action_is_unreadable(args):
        return True
    if not args or args[0] not in WORKTREE_PATH_ACTIONS:
        return False
    forced = bool(FORCE_FLAGS & set(args[1:])) or _short_flags_contain(args[1:], "f")
    if args[0] == "remove" and not forced:
        return False
    return not is_agent_owned_worktree(
        _worktree_path_operand(args[1:], tokens, cwd), cwd
    )


ACQUIRE_SCRIPT = ".agents/scripts/worktree_acquire.py"


def _raw_worktree_add_block_message() -> str:
    """One denial for every raw `git worktree add`: an unledgerized worktree
    is un-attributable state that fail-stops other live runs' invariant checks.
    The acquire script is the only creation path because it ledgerizes what it
    creates."""
    return (
        "Blocked: a raw `git worktree add` creates an unledgerized worktree, "
        "which other live runs' invariant checks read as un-attributable "
        "tampering. Acquire instead: "
        f"`python3 {ACQUIRE_SCRIPT} acquire --name <name> --branch "
        "<branch> --run <run>`."
    )


def _capacity_only_denial(
    segments: list[tuple[list[str], str]],
    cwd: Path | None,
) -> str | None:
    """The backstop sweep for a command whose every segment evaluated safe:
    a raw `git worktree add` against an agent-owned target is denied and
    pointed at the acquire script."""
    try:
        for segment_tokens, _joiner in segments:
            git_command = _extract_git_command(segment_tokens)
            if git_command is None or git_command[0].lower() != "worktree":
                continue
            denial = _worktree_add_acquire_denial(git_command[1], segment_tokens, cwd)
            if denial is not None:
                return denial
    except ValueError:
        return _generic_block_message(" ".join(next(tokens for tokens, _ in segments)))
    return None


def _worktree_add_acquire_denial(
    args: list[str],
    tokens: list[str],
    cwd: Path | None,
) -> str | None:
    """Unconditionally refuse raw `git worktree add` against an agent-owned
    target and point at the acquire script."""
    if not args or args[0] != "add":
        return None
    if not is_agent_owned_worktree(_worktree_path_operand(args[1:], tokens, cwd), cwd):
        return None
    return _raw_worktree_add_block_message()


def _reflog_is_dangerous(args: list[str]) -> bool:
    if _action_is_unreadable(args):
        return True
    return bool(args) and args[0] in {"delete", "expire"}


def _remote_is_dangerous(args: list[str]) -> bool:
    return not _is_read_only_remote(args)


def _is_force_delete(args: list[str]) -> bool:
    if _short_flags_contain(args, "D"):
        return True
    has_delete = bool({"-d", "--delete"} & set(args)) or _short_flags_contain(args, "d")
    has_force = bool(FORCE_FLAGS & set(args)) or _short_flags_contain(args, "f")
    return has_delete and has_force


def _is_agent_branch_name(name: str) -> bool:
    return any(name.startswith(prefix) for prefix in FORCE_DELETABLE_BRANCH_PREFIXES)


def _branch_is_dangerous(args: list[str]) -> bool:
    """Force-deleting a branch is dangerous unless EVERY branch operand names
    one of this workflow's own branches."""
    if not _is_force_delete(args):
        return False
    operands = [arg for arg in args if not arg.startswith("-")]
    return not operands or not all(map(_is_agent_branch_name, operands))


def _tag_is_dangerous(args: list[str]) -> bool:
    denying_flags = FORCE_FLAGS | {"-d", "--delete"}
    return bool(denying_flags & set(args)) or _short_flags_contain(args, "fd")


def _reset_is_dangerous(args: list[str]) -> bool:
    return "--hard" in args


def _clean_is_dangerous(args: list[str]) -> bool:
    return not ({"-n", "--dry-run"} & set(args))


def _restore_is_dangerous(args: list[str]) -> bool:
    return not ({"--staged", "-S"} & set(args))


def _submodule_is_dangerous(args: list[str]) -> bool:
    return bool(FORCE_FLAGS & set(args)) or _short_flags_contain(args, "f")


def _gc_is_dangerous(args: list[str]) -> bool:
    return "--aggressive" in args or any(
        arg == "--prune" or arg.startswith("--prune=") for arg in args
    )


SUBCOMMAND_DANGER_CHECKS: dict[str, Callable[[list[str]], bool]] = {
    "stash": _stash_is_dangerous,
    "reflog": _reflog_is_dangerous,
    "remote": _remote_is_dangerous,
    "branch": _branch_is_dangerous,
    "tag": _tag_is_dangerous,
    "reset": _reset_is_dangerous,
    "clean": _clean_is_dangerous,
    "restore": _restore_is_dangerous,
    "submodule": _submodule_is_dangerous,
    "gc": _gc_is_dangerous,
}


def _segment_is_dangerous_git(
    tokens: list[str],
    cwd: Path | None,
    *,
    session_cwd: Path | None = None,
    rev_parse_head: Callable[[Path], str | None] | None = None,
    sha_resolves: Callable[[Path, str], bool] | None = None,
) -> bool:
    git_command = _extract_git_command(tokens)
    if git_command is None:
        return False

    subcommand, args = git_command
    normalized = subcommand.lower()

    if not normalized:
        return True
    if normalized in PLUMBING_SUBCOMMANDS:
        return True

    location = session_cwd if session_cwd is not None else cwd
    in_linked_worktree = _acts_on_a_linked_worktree(tokens, location)
    if "--no-verify" in args and not in_linked_worktree:
        return True

    if normalized == "commit" and (
        commit_no_verify_is_dangerous(
            tokens, args, acts_on_linked_worktree=in_linked_worktree
        )
        or _commit_lands_on_default_branch(tokens, location)
    ):
        return True

    if normalized == "push":
        return (
            push_denial_reason(
                args,
                _effective_checkout_location(tokens, location),
                rev_parse_head,
                sha_resolves,
            )
            != ""
        )

    if normalized == "worktree":
        return _worktree_is_dangerous(args, tokens, location)

    if normalized in AGENT_WORKTREE_RELAXED_SUBCOMMANDS and is_agent_owned_worktree(
        enclosing_checkout_root(_effective_checkout_location(tokens, location)),
        location,
    ):
        return False

    checker = SUBCOMMAND_DANGER_CHECKS.get(normalized)
    if checker is not None:
        return checker(args)

    return normalized in DEFAULT_BLOCKED_GIT_SUBCOMMANDS


def _head_is_git(command_tokens: list[str]) -> bool:
    """True when the head command is git itself, matched on its basename."""
    return bool(command_tokens) and PurePosixPath(command_tokens[0]).name == "git"


def _extract_git_command(tokens: list[str]) -> tuple[str, list[str]] | None:
    command_tokens = strip_shell_wrappers(tokens)
    if not _head_is_git(command_tokens):
        return None

    index = 1
    while index < len(command_tokens):
        token = command_tokens[index]
        if not token.startswith("-"):
            return token, command_tokens[index + 1 :]
        if token in GIT_OPTIONS_WITH_VALUES and index + 1 < len(command_tokens):
            index += 2
            continue
        if any(token.startswith(f"{option}=") for option in GIT_OPTIONS_WITH_VALUES):
            index += 1
            continue
        index += 1

    return None


def _extract_git_location_override(tokens: list[str]) -> str | None:
    """Return the path named by the last `-C`, `--git-dir`, or `--work-tree`
    top-level git option in `tokens`, if any."""
    command_tokens = strip_shell_wrappers(tokens)
    if not _head_is_git(command_tokens):
        return None

    override: str | None = None
    index = 1
    while index < len(command_tokens):
        token = command_tokens[index]
        if not token.startswith("-"):
            break
        if token in GIT_LOCATION_OPTIONS and index + 1 < len(command_tokens):
            override = command_tokens[index + 1]
            index += 2
            continue
        matched = next(
            (opt for opt in GIT_LOCATION_OPTIONS if token.startswith(f"{opt}=")),
            None,
        )
        if matched is not None:
            override = token[len(matched) + 1 :]
            index += 1
            continue
        if token in GIT_OPTIONS_WITH_VALUES and index + 1 < len(command_tokens):
            index += 2
            continue
        if any(token.startswith(f"{option}=") for option in GIT_OPTIONS_WITH_VALUES):
            index += 1
            continue
        index += 1

    return override


_CD_COMMAND_TOKEN_COUNT = 2


def _guaranteed_cwd(
    segments: list[tuple[list[str], str]],
    target_tokens: list[str],
    cwd: Path | None,
) -> Path | None:
    """The session directory the shell is GUARANTEED to be in when the target
    segment runs, or None when the command's own structure cannot guarantee
    any directory."""

    current = cwd
    certain = True
    moved = False
    gating_joiners = ("", "&&")

    for tokens, joiner in segments:
        if tokens is target_tokens:
            if moved and joiner not in gating_joiners and joiner != "||":
                return None
            return current if certain else None
        is_plain_cd = len(tokens) == _CD_COMMAND_TOKEN_COUNT and tokens[0] == "cd"
        if tokens[0:1] == ["cd"] and not is_plain_cd:
            return None
        if not is_plain_cd:
            continue
        if joiner in gating_joiners:
            directory = Path(tokens[1])
            moved = True
            if directory.is_absolute():
                current = directory
            elif current is not None:
                current = current / directory
            else:
                current = None
        elif joiner != "||":
            return None

    return current if certain else None


def _effective_checkout_location(tokens: list[str], cwd: Path | None) -> Path | None:
    """Resolve the effective checkout location for a git invocation."""
    override = _extract_git_location_override(tokens)
    if override is None:
        return cwd

    override_path = Path(override)
    if not override_path.is_absolute() and cwd is not None:
        override_path = cwd / override_path
    return override_path


def _acts_on_a_linked_worktree(tokens: list[str], cwd: Path | None) -> bool:
    """True when the checkout this invocation operates against is a linked
    worktree rather than the main checkout."""
    return cwd_is_linked_worktree(_effective_checkout_location(tokens, cwd))


def _commit_lands_on_default_branch(tokens: list[str], cwd: Path | None) -> bool:
    """True when a `git commit` would land on the default branch, or when the
    checkout's HEAD cannot be read at all (fail closed)."""
    head = read_head(_effective_checkout_location(tokens, cwd))
    return head is None or head == f"ref: refs/heads/{DEFAULT_BRANCH}"


def _is_read_only_remote(args: list[str]) -> bool:
    if not args:
        return True

    action = args[0]
    if action in READ_ONLY_REMOTE_ACTIONS:
        return True

    return all(arg in {"-v", "--verbose"} for arg in args)
