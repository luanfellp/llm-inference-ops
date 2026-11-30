import { parseParams, snapshotFor } from "@/lib/server";

/** Server-Sent Events: one full snapshot per scrape interval. The browser never talks to Prometheus. */
const INTERVAL_MS = Number(process.env.CONSOLE_STREAM_INTERVAL_MS ?? 15000);

export async function GET(request: Request) {
  const params = parseParams(new URL(request.url));
  const encoder = new TextEncoder();
  let timer: ReturnType<typeof setTimeout> | undefined;

  const stream = new ReadableStream({
    async start(controller) {
      const push = async () => {
        if (request.signal.aborted) return;
        try {
          const snap = await snapshotFor(params);
          controller.enqueue(encoder.encode(`event: snapshot\ndata: ${JSON.stringify(snap)}\n\n`));
        } catch {
          controller.enqueue(encoder.encode(`event: failure\ndata: {"message":"snapshot failed"}\n\n`));
        }
        timer = setTimeout(push, INTERVAL_MS);
      };
      request.signal.addEventListener("abort", () => {
        clearTimeout(timer);
        try { controller.close(); } catch { /* already closed */ }
      });
      await push();
    },
    cancel() {
      clearTimeout(timer);
    },
  });

  return new Response(stream, {
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-store, no-transform",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no",
    },
  });
}
