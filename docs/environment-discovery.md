# Ficha de descoberta do ambiente (modelo)

Modelo genérico para descrever um ambiente de inferência antes da integração real. **Não preencha
este arquivo no repositório:** copie para `docs/environment-discovery.private.md` (ignorado pelo
Git) e preencha lá. Valores desconhecidos permanecem `DESCONHECIDO`; não preencher com suposições
(NVIDIA, NVLink, Ubuntu, N réplicas, etc.).

| Campo | Valor | Origem | Responsável | Data |
|---|---|---|---|---|
| Servidor (modelo/fabricante) | DESCONHECIDO | — | — | — |
| Quantidade de GPUs | DESCONHECIDO | — | — | — |
| Engine em uso | DESCONHECIDO | — | — | — |
| Fabricante e modelo das GPUs | DESCONHECIDO | — | — | — |
| VRAM por GPU / partições MIG | DESCONHECIDO | — | — | — |
| Sistema operacional e drivers | DESCONHECIDO | — | — | — |
| Build/commit do llama.cpp | DESCONHECIDO | — | — | — |
| Modo single-model ou router | DESCONHECIDO | — | — | — |
| Modelos, revisões, formatos, quantizações | DESCONHECIDO | — | — | — |
| Réplicas/processos e distribuição entre GPUs | DESCONHECIDO | — | — | — |
| Endpoint de inferência × endpoint de métricas | DESCONHECIDO | — | — | — |
| `--metrics` habilitado? Porta/autenticação | DESCONHECIDO | — | — | — |
| Gateway, balanceador, proxy | DESCONHECIDO | — | — | — |
| Monitoramento já implantado | DESCONHECIDO | — | — | — |
| Janela e recursos reservados para testes | DESCONHECIDO | — | — | — |
| Autorização para publicar evidências do ambiente | DESCONHECIDO (assumir **não**) | — | — | — |

## A registrar quando houver acesso de consulta autorizado

- Identidade estável do host e das GPUs (UUID).
- Identidade de cada processo/réplica e endpoint de métricas correspondente.
- Modelo efetivo por instância; configuração relevante **sanitizada**.
- Versão do exporter de GPU e arquivo de contadores, se houver.
- Snapshot sanitizado de `/metrics` e lista de famílias presentes (→ `fixtures/sanitized/` + proveniência).

Não coletar linhas de comando completas de processos nem dumps de containers (podem conter credenciais).

## Limites operacionais

| Ação | Local / sem acesso | Exige acesso e autorização |
|---|---|---|
| Demo, fixtures, regras, dashboards, testes | ✅ | — |
| Scrape passivo de endpoint já exposto | — | ✅ (alvo explicitamente identificado) |
| Habilitar flags, instalar exporter, mudar auth | — | ✅ etapa separada, pelo responsável |
| Reiniciar serviço, carregar modelos | — | ✅ fora do escopo do monitor |
| Sonda / benchmark (carga ativa) | — | ✅ com orçamento e janela |

## Perfis

- `config/demo.yaml` — perfil demo (público, sintético).
- `config/real.example.yaml` — modelo com placeholders; a cópia real `config/real.yaml` fica fora do Git.
