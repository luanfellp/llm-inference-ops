import { vi } from "vitest";
// "server-only" throws when imported outside a React Server environment; tests run in plain Node.
vi.mock("server-only", () => ({}));
