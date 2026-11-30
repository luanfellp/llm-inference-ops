import type { Locale } from "@/lib/format";

const pt = {
  title: "Serviços de IA",
  subtitle: "Inferência de LLMs em tempo real",
  live: "Ao vivo", stale: "Sem atualização", connecting: "Conectando…",
  updated: "atualizado há", seconds: "s",
  window: "Período",
  speed: "Velocidade de geração", speedUnit: "tokens/s", speedHint: "Tokens gerados por segundo agora, todos os modelos.",
  served: "Tokens no período", servedHint: "Tokens lidos e escritos por todos os modelos no período.",
  online: "Serviços no ar", onlineHint: "Serviços com métricas coletadas na última verificação.",
  used: "Serviços usados", usedHint: "Serviços que processaram ao menos um token no período.",
  inFlight: "Em atendimento", waiting: "Na fila",
  trend: "Geração por modelo", trendHint: "Tokens gerados por segundo, empilhado por modelo.",
  share: "Uso por modelo", shareHint: "Parcela dos tokens do período.",
  services: "Serviços", firstToken: "1ª palavra (p95)", noMeasure: "não medido",
  onlineWord: "No ar", offlineWord: "Fora do ar",
  gpus: "GPUs", gpusHint: "Memória (VRAM), uso, temperatura e potência por GPU física.",
  vram: "VRAM", util: "Uso", temp: "Temp.", power: "Potência", free: "livre", unmapped: "em uso · serviço não mapeado",
  healthy: "Sem erros", gpuError: "Erro de GPU", noGpu: "Medição de GPU não instalada",
  alerts: "Alertas", noAlerts: "Nenhum alerta ativo",
  noData: "Sem dados", absentNote: "Quadros vazios significam sem medição — nunca zero.",
  source: "Fonte",
};
const en: typeof pt = {
  title: "AI Services", subtitle: "LLM inference in real time",
  live: "Live", stale: "Not updating", connecting: "Connecting…",
  updated: "updated", seconds: "s ago",
  window: "Period",
  speed: "Generation speed", speedUnit: "tokens/s", speedHint: "Tokens generated per second right now, all models.",
  served: "Tokens in period", servedHint: "Tokens read and written by all models in the period.",
  online: "Services online", onlineHint: "Services whose metrics were collected on the last check.",
  used: "Services used", usedHint: "Services that processed at least one token in the period.",
  inFlight: "Being answered", waiting: "Waiting",
  trend: "Generation by model", trendHint: "Tokens generated per second, stacked by model.",
  share: "Usage by model", shareHint: "Share of the period's tokens.",
  services: "Services", firstToken: "First token (p95)", noMeasure: "not measured",
  onlineWord: "Online", offlineWord: "Offline",
  gpus: "GPUs", gpusHint: "Memory (VRAM), usage, temperature and power per physical GPU.",
  vram: "VRAM", util: "Usage", temp: "Temp.", power: "Power", free: "free", unmapped: "in use · service not mapped",
  healthy: "No errors", gpuError: "GPU error", noGpu: "GPU measurement not installed",
  alerts: "Alerts", noAlerts: "No active alerts",
  noData: "No data", absentNote: "Empty tiles mean no measurement — never zero.",
  source: "Source",
};

export type Dict = typeof pt;
export const DICTS: Record<Locale, Dict> = { "pt-BR": pt, en };
