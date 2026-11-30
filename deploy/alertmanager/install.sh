#!/usr/bin/env bash
# Install or update the InferenceOps Alertmanager as an UNPRIVILEGED user (systemd --user), with
# Telegram notifications. No root, no Docker.
#
#   install.sh               install/update; needs the two secret files below
#   install.sh --test        send a test alert (arrives after group_wait, ~30s)
#   install.sh --uninstall   stop and remove the unit (keeps config and data)
#
# Secret files (create them yourself, mode 600; they never enter the repository):
#   $INFERENCEOPS_CONFIG/telegram.token     bot token from @BotFather
#   $INFERENCEOPS_CONFIG/telegram.chat_id   numeric chat id (groups are negative, e.g. -100...)
#
# Environment:
#   INFERENCEOPS_HOME     install prefix              (default ~/.local/share/inferenceops)
#   INFERENCEOPS_CONFIG   config + secrets directory  (default ~/.config/inferenceops)
#   ALERTMANAGER_LISTEN   listen address              (default 127.0.0.1:9093)
#   ALERTMANAGER_TARBALL  local, already downloaded release tarball (offline install)
set -euo pipefail

AM_VERSION=0.34.2
declare -A AM_SHA256=(
  [amd64]=17ee14acd0f6ba6e25a436ff223d9c17ddd5cf484f543ad12f0932eaa89ba186
  [arm64]=5aaad82e3d167c30c06ce7d38677d2892a6f66f4c3613ea17af7481750fdd0b0
)
PREFIX="${INFERENCEOPS_HOME:-$HOME/.local/share/inferenceops}"
CONF="${INFERENCEOPS_CONFIG:-$HOME/.config/inferenceops}"
LISTEN="${ALERTMANAGER_LISTEN:-127.0.0.1:9093}"
BIN="$PREFIX/alertmanager-$AM_VERSION"
UNIT=inferenceops-alertmanager.service
UNIT_DIR="$HOME/.config/systemd/user"
HERE="$(cd "$(dirname "$0")" && pwd)"

die() { echo "error: $*" >&2; exit 1; }

arch() {
  case "$(uname -m)" in
    x86_64) echo amd64 ;;
    aarch64|arm64) echo arm64 ;;
    *) die "unsupported architecture $(uname -m)" ;;
  esac
}

install_binaries() {
  local a tarball tmp
  a="$(arch)"
  [ -x "$BIN/alertmanager" ] && return 0
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' RETURN
  tarball="${ALERTMANAGER_TARBALL:-}"
  if [ -z "$tarball" ]; then
    tarball="$tmp/alertmanager.tar.gz"
    curl -fsSL -o "$tarball" \
      "https://github.com/prometheus/alertmanager/releases/download/v$AM_VERSION/alertmanager-$AM_VERSION.linux-$a.tar.gz"
  fi
  echo "${AM_SHA256[$a]}  $tarball" | sha256sum -c --quiet - || die "checksum mismatch for $tarball"
  mkdir -p "$BIN"
  tar -xzf "$tarball" -C "$BIN" --strip-components=1 \
    "alertmanager-$AM_VERSION.linux-$a/alertmanager" "alertmanager-$AM_VERSION.linux-$a/amtool"
  echo "installed Alertmanager $AM_VERSION in $BIN"
}

check_secret() {
  local f="$CONF/$1"
  [ -s "$f" ] || die "$f is missing or empty (see the header of this script)"
  [ "$(stat -c %a "$f")" = 600 ] || die "$f must be mode 600 (chmod 600 $f)"
}

stage_config() {
  check_secret telegram.token
  check_secret telegram.chat_id
  grep -Eq '^-?[0-9]+$' "$CONF/telegram.chat_id" || die "telegram.chat_id must be a number"
  mkdir -p "$CONF/alertmanager-templates"
  cp "$HERE/telegram.tmpl" "$CONF/alertmanager-templates/telegram.tmpl"
  sed "s|@CONFIG_DIR@|$CONF|g" "$HERE/alertmanager.yml.tmpl" > "$CONF/alertmanager.yml.new"
  "$BIN/amtool" check-config "$CONF/alertmanager.yml.new" >/dev/null \
    || { rm -f "$CONF/alertmanager.yml.new"; die "amtool rejected the config; nothing was changed"; }
  [ -f "$CONF/alertmanager.yml" ] && cp "$CONF/alertmanager.yml" "$CONF/alertmanager.yml.prev"
  mv "$CONF/alertmanager.yml.new" "$CONF/alertmanager.yml"
}

write_unit() {
  mkdir -p "$UNIT_DIR" "$PREFIX/alertmanager-data"
  # --cluster.listen-address= disables HA gossip: a single local instance.
  cat > "$UNIT_DIR/$UNIT" <<UNIT_EOF
[Unit]
Description=InferenceOps Alertmanager (standalone, unprivileged)
After=network-online.target

[Service]
ExecStart=$BIN/alertmanager --config.file=$CONF/alertmanager.yml --storage.path=$PREFIX/alertmanager-data --web.listen-address=$LISTEN --cluster.listen-address=
ExecReload=/bin/kill -HUP \$MAINPID
Restart=on-failure
RestartSec=10
NoNewPrivileges=true

[Install]
WantedBy=default.target
UNIT_EOF
}

start_or_restart() {
  systemctl --user daemon-reload
  if systemctl --user is-active --quiet "$UNIT"; then
    systemctl --user restart "$UNIT"
  else
    systemctl --user enable --now "$UNIT"
  fi
  sleep 3
  systemctl --user is-active --quiet "$UNIT" || die "$UNIT failed; see: journalctl --user -u $UNIT"
  curl -fsS "http://$LISTEN/-/ready" >/dev/null || die "Alertmanager not ready on $LISTEN"
  echo "running: http://$LISTEN (point Prometheus at it with monitoring.alertmanagers)"
}

case "${1:-}" in
  --uninstall)
    systemctl --user disable --now "$UNIT" 2>/dev/null || true
    rm -f "$UNIT_DIR/$UNIT"
    systemctl --user daemon-reload
    echo "removed $UNIT (config and data kept)"
    ;;
  --test)
    end="$(date -u -d '+5 minutes' +%Y-%m-%dT%H:%M:%SZ)"
    "$BIN/amtool" --alertmanager.url="http://$LISTEN" alert add InferenceOpsTestAlert \
      severity=warning host_id=test \
      --annotation=summary="Test notification from InferenceOps Alertmanager" --end="$end"
    echo "test alert sent; it should reach Telegram in about 30s and resolve after 5 minutes"
    ;;
  -h|--help)
    sed -n '2,19p' "$0"
    ;;
  "")
    install_binaries
    stage_config
    write_unit
    start_or_restart
    ;;
  *) die "unknown argument: $1 (see --help)" ;;
esac
