# Alertmanager with Telegram (standalone, no root)

Delivers the InferenceOps alerts (GPU/XID, engines, scrapes, OpenAI budget) to a Telegram chat.
Runs as an unprivileged `systemd --user` service next to the standalone Prometheus (ADR-022).

## 1. Create the bot and find the chat id

1. In Telegram, talk to `@BotFather`, run `/newbot`, and keep the token.
2. Add the bot to the group that will receive alerts (or open a private chat with it) and send any
   message there.
3. Read the chat id (groups are negative, e.g. `-100…`):

```bash
curl -s "https://api.telegram.org/bot$(cat ~/.config/inferenceops/telegram.token)/getUpdates" | grep -o '"chat":{"id":-\?[0-9]*'
```

If delivery fails with `telegram: chat not found (400)`, the group was probably upgraded to a
supergroup (for example after making the bot an admin), which changes its id to `-100…`. Run
`getUpdates` again and use the id of the `supergroup` chat.

## 2. Store the secrets on the monitoring host (never in the repository)

```bash
install -m 600 /dev/null ~/.config/inferenceops/telegram.token
install -m 600 /dev/null ~/.config/inferenceops/telegram.chat_id
```

Write the token and the chat id into those files with an editor, as the service user: files
created with `sudo` belong to root and the installer cannot use them. The installer refuses files that
are missing, empty or not mode `600`.

## 3. Install and test

```bash
scp deploy/alertmanager/{install.sh,alertmanager.yml.tmpl,telegram.tmpl} USER@HOST:inferenceops-alertmanager/
```

```bash
ssh USER@HOST 'cd inferenceops-alertmanager && ./install.sh && ./install.sh --test'
```

Alertmanager listens on `127.0.0.1:9093` (`ALERTMANAGER_LISTEN`). The config is validated with
`amtool check-config` before it replaces the previous one (`alertmanager.yml.prev` is kept).

## 4. Point Prometheus at it

In the inventory:

```yaml
monitoring:
  layout: bundle
  alertmanagers: ["127.0.0.1:9093"]
```

Render and reinstall the Prometheus bundle (`deploy/standalone`).

## Routing

- `severity=info` alerts are not sent (dashboards only).
- `critical` repeats every hour while firing; others every 4 hours. Resolutions are sent.
- `MetricsScrapeFailed` inhibits missing-metric alerts of the same target.
