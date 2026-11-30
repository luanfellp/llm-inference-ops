#!/usr/bin/env bash
# Install or update the InferenceOps web console as an UNPRIVILEGED user (systemd --user).
# No root, no Docker. Node.js is downloaded (checksum-verified) into the user's prefix.
#
#   install.sh BUNDLE.tgz     install/update from a bundle made by `make console-bundle`
#   install.sh --rollback     restore the previous console build
#   install.sh --uninstall    stop and remove the unit (keeps files and configuration)
#
# Configuration: ~/.config/inferenceops/console.env (mode 600), see deploy/console/README.md.
# Environment:
#   INFERENCEOPS_HOME   install prefix            (default ~/.local/share/inferenceops)
#   CONSOLE_HOST        listen address            (default 127.0.0.1)
#   CONSOLE_PORT        listen port               (default 3300)
#   NODE_TARBALL        local Node.js tarball for offline hosts
set -euo pipefail

NODE_VERSION=24.17.0
NODE_SHA256_X64=ab343a1b747c7cbf3630dfd7dbf818c5423fab2eb4f5ad1afc896f6bd121a917
PREFIX="${INFERENCEOPS_HOME:-$HOME/.local/share/inferenceops}"
ENV_FILE="$HOME/.config/inferenceops/console.env"
HOST="${CONSOLE_HOST:-127.0.0.1}"
PORT="${CONSOLE_PORT:-3300}"
UNIT=inferenceops-console.service
UNIT_DIR="$HOME/.config/systemd/user"
NODE_DIR="$PREFIX/node-v$NODE_VERSION"

die() { echo "error: $*" >&2; exit 1; }

install_node() {
  [ -x "$NODE_DIR/bin/node" ] && return 0
  [ "$(uname -m)" = "x86_64" ] || die "only x86_64 is pinned; set NODE_TARBALL and extend the checksum list"
  local tmp tarball
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' RETURN
  tarball="${NODE_TARBALL:-}"
  if [ -z "$tarball" ]; then
    tarball="$tmp/node.tar.xz"
    curl -fsSL -o "$tarball" "https://nodejs.org/dist/v$NODE_VERSION/node-v$NODE_VERSION-linux-x64.tar.xz"
  fi
  echo "$NODE_SHA256_X64  $tarball" | sha256sum -c --quiet - || die "checksum mismatch for $tarball"
  mkdir -p "$NODE_DIR"
  tar -xJf "$tarball" -C "$NODE_DIR" --strip-components=1
  echo "installed Node.js $NODE_VERSION in $NODE_DIR"
}

check_env_file() {
  [ -f "$ENV_FILE" ] || die "$ENV_FILE not found (see deploy/console/README.md)"
  [ "$(stat -c %a "$ENV_FILE")" = "600" ] || die "$ENV_FILE must be mode 600"
  grep -q '^PROMETHEUS_URL=' "$ENV_FILE" || die "PROMETHEUS_URL missing in $ENV_FILE"
  grep -q '^CONSOLE_USERNAME=' "$ENV_FILE" && grep -q '^CONSOLE_PASSWORD_SHA256=' "$ENV_FILE" \
    || die "CONSOLE_USERNAME / CONSOLE_PASSWORD_SHA256 missing: the console refuses every request without them"
  if grep -q '^CONSOLE_AUTH_DISABLED=1' "$ENV_FILE"; then die "CONSOLE_AUTH_DISABLED is not allowed on a server"; fi
}

stage_bundle() {
  local bundle="$1"
  [ -f "$bundle" ] || die "bundle $bundle not found"
  rm -rf "$PREFIX/console.new"
  mkdir -p "$PREFIX/console.new"
  tar -xzf "$bundle" -C "$PREFIX/console.new"
  [ -f "$PREFIX/console.new/server.js" ] || die "bundle has no server.js (build with output: standalone)"
  rm -rf "$PREFIX/console.prev"
  [ -d "$PREFIX/console" ] && mv "$PREFIX/console" "$PREFIX/console.prev"
  mv "$PREFIX/console.new" "$PREFIX/console"
}

write_unit() {
  mkdir -p "$UNIT_DIR"
  cat > "$UNIT_DIR/$UNIT" <<EOF
[Unit]
Description=InferenceOps web console (standalone Next.js, unprivileged)
After=network-online.target inferenceops-prometheus.service

[Service]
WorkingDirectory=$PREFIX/console
EnvironmentFile=$ENV_FILE
Environment=NODE_ENV=production HOSTNAME=$HOST PORT=$PORT NEXT_TELEMETRY_DISABLED=1
ExecStart=$NODE_DIR/bin/node server.js
Restart=on-failure
RestartSec=5
NoNewPrivileges=true

[Install]
WantedBy=default.target
EOF
}

start() {
  systemctl --user daemon-reload
  if systemctl --user is-active --quiet "$UNIT"; then systemctl --user restart "$UNIT"; else systemctl --user enable --now "$UNIT"; fi
  local code=""
  for _ in $(seq 1 20); do
    code="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/" || true)"
    [ "$code" = "401" ] && break
    sleep 1
  done
  [ "$code" = "401" ] || die "console did not answer with 401 (auth required); got '$code'. journalctl --user -u $UNIT"
  echo "running on $HOST:$PORT (unauthenticated request → 401, as expected)"
  [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" = "yes" ] \
    || echo "note: lingering is off; ask an administrator: sudo loginctl enable-linger $USER"
}

case "${1:-}" in
  --uninstall)
    systemctl --user disable --now "$UNIT" 2>/dev/null || true
    rm -f "$UNIT_DIR/$UNIT"; systemctl --user daemon-reload
    echo "removed $UNIT (files kept in $PREFIX/console)" ;;
  --rollback)
    [ -d "$PREFIX/console.prev" ] || die "no previous build"
    rm -rf "$PREFIX/console.bad"; mv "$PREFIX/console" "$PREFIX/console.bad"; mv "$PREFIX/console.prev" "$PREFIX/console"
    check_env_file; write_unit; start ;;
  ""|-h|--help) sed -n '2,13p' "$0" ;;
  *) check_env_file; install_node; stage_bundle "$1"; write_unit; start ;;
esac
