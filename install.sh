#!/usr/bin/env bash
# Install the agentic-workflows system into a target repository.
#
# Usage: ./install.sh [--copy] [--force] [--hosts all|claude,codex,omp] [target-repo]
#   (default target: the current directory; default hosts: all)
#
#   --copy   copy .agents/ into the target instead of symlinking. A copied
#            tree no longer tracks this repo's updates, and must keep
#            agentic_workflows/ vendored alongside to work — prefer the
#            default symlink mode.
#   --force  replace an existing .agents entry that was not installed by
#            this script (it is backed up first, never deleted).
#   --hosts  comma-separated subset of: claude, codex, omp, or 'all' (default).
#
# What it creates in the target:
#   .agents                        -> symlink to this repo's .agents (or --copy)
#   .agents.local.toml             consumer-local config overrides (if absent)
#   .claude/commands               -> ../.agents/workflows   (slash commands)
#   .claude/skills                 -> ../.agents/skills      (skills)
#   .claude/output-styles/         low-cognitive-load output style
#   .claude/rules/<rule>.md        per-file links, auto-loaded ambient rules
#   .claude/agents/<name>.md       per-file links (specialists + skill agents)
#   .claude/settings.json          merges this system's hook wiring + permissions
#   .codex/config.toml & agents/   generated Codex config and specialist profiles
#   .codex/hooks.json              Codex PreToolUse + response-contract hooks
#   .omp/agents/, settings.json,   OMP roster links, model map, hook bridge,
#   config.yml, hooks/, profiles/  baseline config, and provider profiles
#
# Idempotent: re-running repairs missing links, regenerates host rosters,
# and re-merges settings. A backup of any settings.json it modifies is kept.

set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODE="symlink"
FORCE=0
HOSTS="all"
TARGET=""

while [ "$#" -gt 0 ]; do
  case "$1" in
    --copy) MODE="copy"; shift ;;
    --force) FORCE=1; shift ;;
    --hosts)
      [ "$#" -ge 2 ] || { echo "error: --hosts requires a value" >&2; exit 2; }
      HOSTS="$2"; shift 2 ;;
    --hosts=*)
      HOSTS="${1#--hosts=}"; shift ;;
    -h|--help) sed -n '2,29p' "${BASH_SOURCE[0]}"; exit 0 ;;
    -*) echo "unexpected option: $1" >&2; exit 2 ;;
    *)
      if [ -z "$TARGET" ]; then TARGET="$1"; shift
      else echo "unexpected argument: $1" >&2; exit 2
      fi ;;
  esac
done

TARGET="${TARGET:-$PWD}"
TARGET="$(cd "$TARGET" && pwd)"

want_host() {
  local needle="$1"
  [ "$HOSTS" = "all" ] && return 0
  case ",$HOSTS," in
    *",$needle,"*) return 0 ;;
    *) return 1 ;;
  esac
}

# Validate --hosts tokens up front
if [ "$HOSTS" != "all" ]; then
  IFS=',' read -ra _host_tokens <<< "$HOSTS"
  for _tok in "${_host_tokens[@]}"; do
    case "$_tok" in
      claude|codex|omp) ;;
      *) echo "error: unknown host '$_tok' (expected all, claude, codex, omp)" >&2; exit 2 ;;
    esac
  done
fi

[ -d "$SRC/.agents" ] || { echo "error: $SRC/.agents not found; run from a checkout of this repo" >&2; exit 1; }
command -v python3 >/dev/null || { echo "error: python3 is required (hooks and scripts run on it)" >&2; exit 1; }

echo "Installing agentic-workflows"
echo "  source: $SRC"
echo "  target: $TARGET"
echo "  mode:   $MODE"
echo "  hosts:  $HOSTS"

# --- .agents tree ---------------------------------------------------------
# Self-hosting (target == this repo) already has the real .agents tree.
if [ "$TARGET" != "$SRC" ]; then
  if [ -L "$TARGET/.agents" ]; then
    ln -sfn "$SRC/.agents" "$TARGET/.agents"
    echo "  .agents        -> $SRC/.agents (relinked)"
  elif [ -e "$TARGET/.agents" ]; then
    if [ "$MODE" = "copy" ]; then
      echo "  .agents        exists and is a real directory; --copy merge skipped (leaving as-is)"
    elif [ "$FORCE" -eq 1 ]; then
      STAMP="$(date +%Y%m%d-%H%M%S)"
      mv "$TARGET/.agents" "$TARGET/.agents.pre-agentic-workflows.$STAMP"
      echo "  .agents        backed up to .agents.pre-agentic-workflows.$STAMP, replacing with symlink"
      ln -s "$SRC/.agents" "$TARGET/.agents"
    else
      echo "  .agents        exists and is not ours; refusing (use --force to back it up and replace)" >&2
      exit 1
    fi
  else
    if [ "$MODE" = "copy" ]; then
      cp -R "$SRC/.agents" "$TARGET/.agents"
      echo "  .agents        copied"
    else
      ln -s "$SRC/.agents" "$TARGET/.agents"
      echo "  .agents        -> $SRC/.agents"
    fi
  fi
fi

# --- consumer-local config ------------------------------------------------
# Self-hosting (target == this repo) uses .agents/config.toml directly.
if [ "$TARGET" != "$SRC" ]; then
  if [ ! -f "$TARGET/.agents.local.toml" ]; then
    cat > "$TARGET/.agents.local.toml" <<'TOML'
# Consumer-local overrides for the agentic-workflows system.
# This file is read INSTEAD of .agents/config.toml when present, and is
# machine-local: it lives outside any symlinked .agents tree on purpose.

[worktrees]
max_concurrent = 3

[project]
verify_cmd = "make verify"
# quick_check_cmd = "pre-commit run --files"
# test_cmd = "pytest -q"

# [spike]
# fixture = "path/to/fixture"
TOML
    echo "  .agents.local.toml written (adjust verify_cmd and max_concurrent as needed)"
  else
    echo "  .agents.local.toml already present; left as-is"
  fi
fi

# --- Claude Code / Claude Desktop projections -----------------------------
if want_host claude; then
  mkdir -p "$TARGET/.claude"

  ln -sfn ../.agents/workflows "$TARGET/.claude/commands"
  if [ ! -e "$TARGET/.claude/skills" ] || [ -L "$TARGET/.claude/skills" ]; then
    ln -sfn ../.agents/skills "$TARGET/.claude/skills"
  else
    echo "  .claude/skills exists and is not a symlink; leaving as-is" >&2
  fi
  echo "  .claude/commands, .claude/skills linked"

  # output styles
  mkdir -p "$TARGET/.claude/output-styles"
  if [ "$TARGET" != "$SRC" ] && [ -f "$SRC/.claude/output-styles/low-cognitive-load.md" ]; then
    if [ ! -f "$TARGET/.claude/output-styles/low-cognitive-load.md" ]; then
      cp "$SRC/.claude/output-styles/low-cognitive-load.md" "$TARGET/.claude/output-styles/low-cognitive-load.md"
    fi
  fi

  # rules: per-file links, excluding the set owned by
  # agentic_workflows/claude_projection.py's CLAUDE_RULES_EXCLUDED constant.
  mkdir -p "$TARGET/.claude/rules"
  EXCLUDED_RULES="$(python3 - "$SRC" << 'PYEOF'
import sys
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from agentic_workflows.claude_projection import CLAUDE_RULES_EXCLUDED

print("\n".join(sorted(CLAUDE_RULES_EXCLUDED)))
PYEOF
  )" || {
    echo "  cannot read CLAUDE_RULES_EXCLUDED from $SRC; refusing to project rules" >&2
    exit 1
  }
  for src_rule in "$SRC"/.agents/rules/*.md; do
    [ -f "$src_rule" ] || continue
    name="$(basename "$src_rule")"
    skip=""
    for excluded in $EXCLUDED_RULES; do
      if [ "$name" = "$excluded" ]; then skip=1; break; fi
    done
    if [ -n "$skip" ]; then
      if [ -L "$TARGET/.claude/rules/$name" ]; then
        rm "$TARGET/.claude/rules/$name"
        echo "  pruned excluded rule link $name"
      fi
      continue
    fi
    ln -sfn "../../.agents/rules/$name" "$TARGET/.claude/rules/$name"
  done
  for link in "$TARGET"/.claude/rules/*.md; do
    [ -L "$link" ] || continue
    if [ ! -e "$link" ]; then rm "$link"; echo "  pruned stale rule link $(basename "$link")"; fi
  done
  echo "  .claude/rules  linked ($(ls "$TARGET/.claude/rules" | wc -l | tr -d ' ') rules)"

  # agents: specialists, skill-private agents (<skill>-<agent> naming), and
  # the architect workflow projected as a dispatchable agent.
  mkdir -p "$TARGET/.claude/agents"
  for src_agent in "$SRC"/.agents/specialists/*.md; do
    [ -f "$src_agent" ] || continue
    name="$(basename "$src_agent")"
    ln -sfn "../../.agents/specialists/$name" "$TARGET/.claude/agents/$name"
  done
  for skill_agents_dir in "$SRC"/.agents/skills/*/agents; do
    [ -d "$skill_agents_dir" ] || continue
    skill="$(basename "$(dirname "$skill_agents_dir")")"
    for src_agent in "$skill_agents_dir"/*.md; do
      [ -f "$src_agent" ] || continue
      name="$(basename "$src_agent")"
      ln -sfn "../../.agents/skills/$skill/agents/$name" "$TARGET/.claude/agents/$skill-$name"
    done
  done
  if [ -f "$SRC/.agents/workflows/architect.md" ]; then
    ln -sfn "../../.agents/workflows/architect.md" "$TARGET/.claude/agents/architect.md"
  fi
  for link in "$TARGET"/.claude/agents/*.md; do
    [ -L "$link" ] || continue
    if [ ! -e "$link" ]; then rm "$link"; echo "  pruned stale agent link $(basename "$link")"; fi
  done
  echo "  .claude/agents linked ($(ls "$TARGET/.claude/agents" | wc -l | tr -d ' ') agents)"

  # settings.json merge
  python3 "$SRC/.agents/scripts/install_settings_merge.py" \
    --source "$SRC/.claude/settings.json" --target "$TARGET/.claude/settings.json"
fi

# --- Codex projections ----------------------------------------------------
if want_host codex; then
  mkdir -p "$TARGET/.codex"
  if [ "$TARGET" != "$SRC" ] && [ -f "$SRC/.codex/hooks.json" ]; then
    if [ ! -f "$TARGET/.codex/hooks.json" ]; then
      cp "$SRC/.codex/hooks.json" "$TARGET/.codex/hooks.json"
      echo "  .codex/hooks.json written"
    else
      echo "  .codex/hooks.json already present; left as-is"
    fi
  fi
  python3 "$SRC/.agents/scripts/generate_codex_setup.py" --root "$TARGET"
  echo "  .codex/config.toml & .codex/agents/ generated"
fi

# --- OMP projections ------------------------------------------------------
if want_host omp; then
  mkdir -p "$TARGET/.omp/hooks/pre" "$TARGET/.omp/profiles"
  if [ "$TARGET" != "$SRC" ]; then
    if [ ! -f "$TARGET/.omp/config.yml" ] && [ -f "$SRC/.omp/config.yml" ]; then
      cp "$SRC/.omp/config.yml" "$TARGET/.omp/config.yml"
      echo "  .omp/config.yml written"
    fi
    if [ ! -f "$TARGET/.omp/hooks/pre/repo-guards.ts" ] && [ -f "$SRC/.omp/hooks/pre/repo-guards.ts" ]; then
      cp "$SRC/.omp/hooks/pre/repo-guards.ts" "$TARGET/.omp/hooks/pre/repo-guards.ts"
      echo "  .omp/hooks/pre/repo-guards.ts written"
    fi
    for prof in "$SRC"/.omp/profiles/*.yml; do
      [ -f "$prof" ] || continue
      pname="$(basename "$prof")"
      if [ ! -f "$TARGET/.omp/profiles/$pname" ]; then
        cp "$prof" "$TARGET/.omp/profiles/$pname"
      fi
    done
  fi
  python3 "$SRC/.agents/scripts/generate_omp_roster.py" --root "$TARGET"
fi

# --- Sync concurrency cap across present host configs ---------------------
if [ -f "$TARGET/.claude/settings.json" ] || [ -f "$TARGET/.omp/config.yml" ]; then
  python3 "$SRC/.agents/scripts/sync_claude_subagent_limit.py" --root "$TARGET"
fi

echo
echo "Done. Next steps:"
echo "  1. Review $TARGET/.claude/settings.json (a .bak was kept if it changed)."
echo "  2. Set [project] verify_cmd (and optional quick_check_cmd / test_cmd) in .agents.local.toml."
echo "  3. For PR landing: authenticate once with 'gh auth login'."
echo "  4. Restart your Claude Code / Codex / Antigravity / OMP session so projections are picked up."
