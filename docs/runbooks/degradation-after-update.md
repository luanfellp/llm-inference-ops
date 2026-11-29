# Runbook — Degradação após atualização

1. Identifique commit/imagem/configuração anterior e atual (`engine_revision` no inventário).
2. Verifique o contrato: `inferenceops inspect-fixture <snapshot> --profile <perfil>`.
3. A população ou definição de algum indicador mudou? (release notes da engine, `# HELP`).
4. Compare workload equivalente — benchmark é P2 e exige autorização e janela.
5. Registre resultado e recomendação; rollback apenas pelo processo definido para o serviço.
