#!/usr/bin/env bash
# Install or update a standalone InferenceOps Prometheus as an UNPRIVILEGED user (systemd --user).
# No root, no Docker. Run it on the monitoring host, from a directory that holds this script.
#
#   install.sh BUNDLE_DIR      install/update using a rendered bundle (monitoring.layout: bundle)
#   install.sh --uninstall     stop and remove the unit (keeps data and config)
#   install.sh --rollback      restore the previous config and reload
#
# Environment:
#   INFERENCEOPS_HOME     install prefix          (default ~/.local/share/inferenceops)
#   INFERENCEOPS_LISTEN   Prometheus listen addr  (default 127.0.0.1:9091)
#   PROMETHEUS_TARBALL    use a local, already downloaded release tarball (offline install)
#
# If $INFERENCEOPS_HOME/web.yml exists it is passed as --web.config.file (TLS / basic auth).
set -euo pipefail

PROM_VERSION=3.5.0
declare -A PROM_SHA256=(
  [amd64]=e811827af26d822afb09a4f28314f61b618b12cff5369835a67f674d8b46f39a
  [arm64]=173389cc42bf09c4e6e54cb53fa07a5a835d7c261e14775d2183181d6e385d1c
)
PREFIX="${INFERENCEOPS_HOME:-$HOME/.local/share/inferenceops}"
LISTEN="${INFERENCEOPS_LISTEN:-127.0.0.1:9091}"
UNIT=inferenceops-prometheus.service
UNIT_DIR="$HOME/.config/systemd/user"

die() { echo "error: $*" >&2; exit 1; }

arch() {
  case "$(uname -m)" in
    x86_64) echo amd64 ;;
    aarch64|arm64) echo arm64 ;;
    *) die "unsupported architecture $(uname -m)" ;;
  esac
}

install_binaries() {
  local a bin tarball tmp
  a="$(arch)"
  bin="$PREFIX/prometheus-$PROM_VERSION"
  [ -x "$bin/prometheus" ] && return 0
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' RETURN
  tarball="${PROMETHEUS_TARBALL:-}"
  if [ -z "$tarball" ]; then
    tarball="$tmp/prometheus.tar.gz"
    curl -fsSL -o "$tarball" \
      "https://github.com/prometheus/prometheus/releases/download/v$PROM_VERSION/prometheus-$PROM_VERSION.linux-$a.tar.gz"
  fi
  echo "${PROM_SHA256[$a]}  $tarball" | sha256sum -c --quiet - || die "checksum mismatch for $tarball"
  mkdir -p "$bin"
  tar -xzf "$tarball" -C "$bin" --strip-components=1 \
    "prometheus-$PROM_VERSION.linux-$a/prometheus" "prometheus-$PROM_VERSION.linux-$a/promtool"
  echo "installed Prometheus $PROM_VERSION in $bin"
}

env_value() {  # read KEY=VALUE from the bundle's compose.env
  sed -n "s/^$1=//p" "$PREFIX/config/compose.env" | tail -1
}

write_unit() {
  local bin="$PREFIX/prometheus-$PROM_VERSION" web=""
  [ -f "$PREFIX/web.yml" ] && web="--web.config.file=$PREFIX/web.yml"
  mkdir -p "$UNIT_DIR" "$PREFIX/data"
  cat > "$UNIT_DIR/$UNIT" <<EOF
[Unit]
Description=InferenceOps Prometheus (standalone, unprivileged)
After=network-online.target

[Service]
ExecStart=$bin/prometheus --config.file=$PREFIX/config/prometheus.yml --storage.tsdb.path=$PREFIX/data --storage.tsdb.retention.time=$(env_value PROM_RETENTION_TIME) --storage.tsdb.retention.size=$(env_value PROM_RETENTION_SIZE) --web.listen-address=$LISTEN $web
ExecReload=/bin/kill -HUP \$MAINPID
Restart=on-failure
RestartSec=10
NoNewPrivileges=true

[Install]
WantedBy=default.target
EOF
}

stage_config() {
  local bundle="$1" bin="$PREFIX/prometheus-$PROM_VERSION"
  [ -f "$bundle/prometheus.yml" ] || die "$bundle/prometheus.yml not found (run inferenceops render)"
  grep -q '^- rules/\*.yml' "$bundle/prometheus.yml" \
    || die "$bundle was not rendered with monitoring.layout: bundle"
  rm -rf "$PREFIX/config.new"
  mkdir -p "$PREFIX/config.new"
  cp -R "$bundle"/. "$PREFIX/config.new"/
  (cd "$PREFIX/config.new" && "$bin/promtool" check config prometheus.yml >/dev/null) \
    || die "promtool rejected the bundle; nothing was changed"
  rm -rf "$PREFIX/config.prev"
  [ -d "$PREFIX/config" ] && mv "$PREFIX/config" "$PREFIX/config.prev"
  mv "$PREFIX/config.new" "$PREFIX/config"
}

start_or_reload() {
  systemctl --user daemon-reload
  if systemctl --user is-active --quiet "$UNIT"; then
    systemctl --user restart "$UNIT"   # restart: flags (retention, listen) may have changed
  else
    systemctl --user enable --now "$UNIT"
  fi
  sleep 3
  systemctl --user is-active --quiet "$UNIT" || die "$UNIT failed; see: journalctl --user -u $UNIT"
  echo "running: http://$LISTEN"
  if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" != "yes" ]; then
    echo "note: lingering is off, so the service stops at logout and will not start after a reboot."
    echo "      ask an administrator to run once: sudo loginctl enable-linger $USER"
  fi
}

case "${1:-}" in
  --uninstall)
    systemctl --user disable --now "$UNIT" 2>/dev/null || true
    rm -f "$UNIT_DIR/$UNIT"
    systemctl --user daemon-reload
    echo "removed $UNIT (data and config kept in $PREFIX)"
    ;;
  --rollback)
    [ -d "$PREFIX/config.prev" ] || die "no previous config in $PREFIX/config.prev"
    rm -rf "$PREFIX/config.bad"
    mv "$PREFIX/config" "$PREFIX/config.bad"
    mv "$PREFIX/config.prev" "$PREFIX/config"
    write_unit
    start_or_reload
    ;;
  ""|-h|--help)
    sed -n '2,15p' "$0"
    ;;
  *)
    mkdir -p "$PREFIX"
    install_binaries
    stage_config "$1"
    write_unit
    start_or_reload
    ;;
esac
