#!/usr/bin/env sh
set -eu

REPO_URL="${CHRONICLE_REPO_URL:-https://github.com/codebyvimal/chronicle.git}"
INSTALL_DIR="${CHRONICLE_HOME:-$HOME/.agents/skills/chronicle}"
BIN_DIR="${CHRONICLE_BIN_DIR:-$HOME/.local/bin}"

if ! command -v git >/dev/null 2>&1; then
  echo "Error: git is required to install chronicle." >&2
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 (3.8+) is required to run chronicle." >&2
  exit 1
fi

mkdir -p "$(dirname "$INSTALL_DIR")"

if [ -d "$INSTALL_DIR/.git" ]; then
  echo "Updating chronicle in $INSTALL_DIR..."
  git -C "$INSTALL_DIR" pull --ff-only
elif [ -e "$INSTALL_DIR" ]; then
  echo "Error: $INSTALL_DIR already exists and is not a git repository." >&2
  echo "Remove it or set CHRONICLE_HOME to another path and re-run." >&2
  exit 1
else
  echo "Cloning chronicle into $INSTALL_DIR..."
  git clone --depth 1 "$REPO_URL" "$INSTALL_DIR"
fi

chmod +x "$INSTALL_DIR/chronicle.py"

link_skill() {
  agent_root="$1"
  skills_dir="$2"
  target="$skills_dir/chronicle"
  if [ -d "$agent_root" ]; then
    mkdir -p "$skills_dir"
    if [ -L "$target" ] || [ ! -e "$target" ]; then
      ln -sfn "$INSTALL_DIR" "$target"
      echo "Linked skill -> $target"
    fi
  fi
}

link_skill "$HOME/.claude" "$HOME/.claude/skills"
link_skill "$HOME/.codex" "$HOME/.codex/skills"
link_skill "$HOME/.cursor" "$HOME/.cursor/skills"
link_skill "$HOME/.config/opencode" "$HOME/.config/opencode/skills"
link_skill "$HOME/.gemini/antigravity" "$HOME/.gemini/antigravity/skills"
link_skill "$HOME/.gemini/config" "$HOME/.gemini/config/skills"

mkdir -p "$BIN_DIR"
if [ -L "$BIN_DIR/chronicle" ] || [ ! -e "$BIN_DIR/chronicle" ]; then
  ln -sfn "$INSTALL_DIR/chronicle.py" "$BIN_DIR/chronicle"
  echo "Linked CLI   -> $BIN_DIR/chronicle"
fi

echo ""
echo "chronicle installed successfully."
echo "Next step: open any coding agent and ask:"
echo "  \"Build my chronicle in ~/my-chronicle from my GitHub @username and ~/Code.\""
echo ""
echo "Or preview built-in demos right now:"
echo "  python3 \"$INSTALL_DIR/chronicle.py\" demo --out-dir /tmp/chronicle-demos"
