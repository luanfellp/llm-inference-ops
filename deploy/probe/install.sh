#!/usr/bin/env bash
# Install or update the InferenceOps probe runner (PROBE-01) as an UNPRIVILEGED user
# (systemd --user). Needs only python3 (standard library); no pip, no root, no Docker.
#
#   install.sh RUNNER_PY PROBE_JSON   install/update (probe.json comes from `inferenceops render`)
#   install.sh --once                 run every installed probe once and print the results
#   install.sh --uninstall            stop and remove the unit (keeps files)
#
# The runner sends real inference requests: it refuses to start unless the rendered config has
# active_probes.enabled (which itself requires safety.allow_inference_requests in the inventory).
set -euo pipefail

PREFIX="${INFERENCEOPS_HOME:-$HOME/.local/share/inferenceops}/probe"
UNIT=inferenceops-probe.service
UNIT_DIR="$HOME/.config/systemd/user"
PY="$(command -v python3 || true)"

die() { echo "error: $*" >&2; exit 1; }
[ -n "$PY" ] || die "python3 not found"
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 10))' || die "python3 >= 3.10 required"

write_unit() {
  mkdir -p "$UNIT_DIR"
  cat > "$UNIT_DIR/$UNIT" <<UNIT_EOF
[Unit]
Description=InferenceOps probe runner (client-side SLO probe, unprivileged)
After=network-online.target

[Service]
ExecStart=$PY -I $PREFIX/runner.py --config $PREFIX/probe.json
Restart=on-failure
RestartSec=30
NoNewPrivileges=true

[Install]
WantedBy=default.target
UNIT_EOF
}

case "${1:-}" in
  --uninstall)
    systemctl --user disable --now "$UNIT" 2>/dev/null || true
    rm -f "$UNIT_DIR/$UNIT"
    systemctl --user daemon-reload
    echo "removed $UNIT (files kept in $PREFIX)"
    ;;
  --once)
    "$PY" -I "$PREFIX/runner.py" --config "$PREFIX/probe.json" --once
    ;;
  ""|-h|--help)
    sed -n '2,11p' "$0"
    ;;
  *)
    [ $# -eq 2 ] || die "usage: install.sh RUNNER_PY PROBE_JSON"
    mkdir -p "$PREFIX"
    "$PY" -I "$1" --config "$2" --check || die "config rejected; nothing was changed"
    install -m 644 "$1" "$PREFIX/runner.py"
    install -m 600 "$2" "$PREFIX/probe.json"
    write_unit
    systemctl --user daemon-reload
    systemctl --user enable "$UNIT" >/dev/null 2>&1
    systemctl --user restart "$UNIT"
    sleep 3
    systemctl --user is-active --quiet "$UNIT" || die "$UNIT failed; see: journalctl --user -u $UNIT"
    listen="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["listen"])' "$PREFIX/probe.json")"
    curl -fsS "http://$listen/metrics" >/dev/null || die "metrics not served on $listen"
    echo "running: metrics on http://$listen/metrics; first attempts start within ~30s"
    ;;
esac
