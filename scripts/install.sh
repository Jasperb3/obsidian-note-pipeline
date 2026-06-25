#!/bin/bash
set -euo pipefail

PIPELINE_DIR="$HOME/.local/share/obsidian-pipeline"
VENV_DIR="$PIPELINE_DIR/.venv"
CONFIG_DIR="$HOME/.config/obsidian-pipeline"
BIN_DIR="$HOME/.local/bin"
SYSTEMD_USER_DIR="$HOME/.config/systemd/user"

echo "=== Obsidian Pipeline Installer ==="
echo

# --- Python venv ---
echo "Creating Python virtual environment..."
python3 -m venv "$VENV_DIR"
source "$VENV_DIR/bin/activate"
pip install --quiet --upgrade pip
pip install --quiet -r "$PIPELINE_DIR/requirements.txt"
echo "✅ Dependencies installed"

# --- Config file ---
mkdir -p "$CONFIG_DIR"
CONFIG_FILE="$CONFIG_DIR/config.yaml"
if [[ ! -f "$CONFIG_FILE" ]]; then
  cp "$PIPELINE_DIR/config/taxonomy.yaml" "$CONFIG_DIR/taxonomy.yaml"
  cp "$PIPELINE_DIR/config/config.example.yaml" "$CONFIG_FILE"
  echo "✅ Config created at $CONFIG_FILE (from config.example.yaml — edit vault_path and model)"
else
  echo "ℹ️  Config already exists at $CONFIG_FILE (not overwritten)"
fi

# Copy vault style guide
cp "$PIPELINE_DIR/config/vault_style.md" "$CONFIG_DIR/vault_style.md"

# --- note CLI symlink ---
mkdir -p "$BIN_DIR"
chmod +x "$PIPELINE_DIR/scripts/note"
LINK="$BIN_DIR/note"
if [[ -L "$LINK" ]] || [[ -f "$LINK" ]]; then
  rm "$LINK"
fi
ln -s "$PIPELINE_DIR/scripts/note" "$LINK"
echo "✅ Symlinked: $LINK → $PIPELINE_DIR/scripts/note"

if [[ ":$PATH:" != *":$BIN_DIR:"* ]]; then
  echo "⚠️  $BIN_DIR is not on your PATH. Add this to ~/.zshrc:"
  echo "   export PATH=\"\$HOME/.local/bin:\$PATH\""
fi

# --- systemd user unit ---
mkdir -p "$SYSTEMD_USER_DIR"
cp "$PIPELINE_DIR/systemd/obsidian-watcher.service" "$SYSTEMD_USER_DIR/obsidian-watcher.service"
echo "✅ systemd unit installed"

# Check systemd is available
if ! command -v systemctl &>/dev/null; then
  echo "⚠️  systemctl not found. The watcher daemon will not auto-start."
else
  systemctl --user daemon-reload 2>/dev/null || true
fi

# --- WSL2 checks ---
echo
echo "=== WSL2 Checks ==="

# Check systemd enabled in WSL
if [[ -f /etc/wsl.conf ]]; then
  if grep -q "systemd=true" /etc/wsl.conf; then
    echo "✅ systemd is enabled in WSL"
  else
    echo "⚠️  systemd not enabled in WSL. Add to /etc/wsl.conf (requires sudo):"
    echo "   [boot]"
    echo "   systemd=true"
    echo "   Then run: wsl.exe --shutdown  (from PowerShell) and reopen."
  fi
else
  echo "⚠️  /etc/wsl.conf not found. Create it (sudo) with:"
  echo "   [boot]"
  echo "   systemd=true"
fi

# Enable linger (no sudo required)
if command -v loginctl &>/dev/null; then
  loginctl enable-linger "$USER" 2>/dev/null && echo "✅ loginctl linger enabled"
fi

# --- OpenAI key reminder ---
echo
echo "=== OpenAI API Key Setup ==="
echo "Add this to ~/.zshrc so the watcher daemon can use OpenAI:"
echo
echo '   export OPENAI_API_KEY="sk-proj-..."'
echo '   systemctl --user import-environment OPENAI_API_KEY 2>/dev/null || true'
echo

# --- Vault path check ---
VAULT_PATH=$(python3 -c "
import yaml, sys
with open('$CONFIG_FILE') as f:
    c = yaml.safe_load(f)
print(c.get('vault_path', ''))
" 2>/dev/null || echo "")

if [[ -n "$VAULT_PATH" ]] && [[ -d "$VAULT_PATH" ]]; then
  echo "✅ Vault path exists: $VAULT_PATH"
  # Ensure _SYSTEM log dir exists
  mkdir -p "$VAULT_PATH/_SYSTEM"
  mkdir -p "$VAULT_PATH/00-INBOX/_processed"
  mkdir -p "$VAULT_PATH/00-INBOX/_failed"
else
  echo "⚠️  Vault path not found: $VAULT_PATH"
  echo "   Edit $CONFIG_FILE and set vault_path to your Obsidian vault."
fi

# --- State DB dir ---
mkdir -p "$HOME/.local/state/obsidian-pipeline"
echo "✅ State directory ready"

echo
echo "=== Installation Complete ==="
echo
echo "Next steps:"
echo "  1. Edit $CONFIG_FILE to confirm your vault_path"
echo "  2. source ~/.zshrc  (or open a new terminal)"
echo "  3. Test: note 'Hello, this is a test idea'"
echo "  4. Start watcher: systemctl --user enable --now obsidian-watcher"
echo "  5. Check status:  note --status-watcher"
