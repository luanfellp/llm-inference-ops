import { connection } from "next/server";
import { currentBudgetView } from "@/lib/budget";

export async function GET() {
  await connection();
  return Response.json(await currentBudgetView(), { headers: { "Cache-Control": "no-store" } });
}
