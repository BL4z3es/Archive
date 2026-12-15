// Archive memory plugin for OpenClaw (ADR-0018, T-128).
//
// A thin client of the local Archive daemon (context/API.md §7). Interface read
// from OpenClaw main on 2026-12-14 (tasks/T-128-agent-adapters.md):
//   before_prompt_build -> daemon "prompt" event (fresh: full relevant memory each
//                          turn), returned as { prependContext }
//   agent_end           -> daemon "turn" event (user + assistant logged as episodes)
//   session_end         -> daemon "session_end" (task archived and closed)
//   tools               -> every daemon tool, routed to this OpenClaw session
// One Archive session per OpenClaw session key: "openclaw:<sessionKey>".

import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

const TOOLS = JSON.parse(readFileSync(new URL("./tools.json", import.meta.url), "utf8"));
const MAX_CHARS = 9000;

export function archiveHome(config = {}) {
  return config.archiveHome || process.env.ARCHIVE_HOME || join(homedir(), ".archive");
}

export function sessionKey(ctx = {}) {
  return `openclaw:${ctx.sessionKey || ctx.agentId || "default"}`;
}

export class ArchiveDaemon {
  constructor(home, { autostart = true } = {}) {
    this.home = home;
    this.autostart = autostart;
    this.spawned = false;
  }

  info() {
    try {
      return JSON.parse(readFileSync(join(this.home, "daemon.json"), "utf8"));
    } catch {
      return null;
    }
  }

  start() {
    if (this.spawned || !this.autostart) return;
    this.spawned = true;
    const child = spawn("archive", ["daemon", "run"], {
      detached: true,
      stdio: "ignore",
      env: { ...process.env, ARCHIVE_HOME: this.home },
    });
    child.on("error", () => {}); // `archive` not on PATH: memory stays off
    child.unref();
  }

  async request(path, body, timeoutMs = 300000) {
    const info = this.info();
    if (!info) {
      this.start();
      throw new Error("Archive daemon is not running (starting it now)");
    }
    const res = await fetch(`http://127.0.0.1:${info.port}${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: { Authorization: `Bearer ${info.token}`, "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (!res.ok) throw new Error(`Archive daemon HTTP ${res.status}: ${await res.text()}`);
    return res.json();
  }

  async call(session, tool, args) {
    return (await this.request("/v1/call", { session, tool, args: args || {} })).text;
  }

  async event(session, name, payload, timeoutMs = 10000) {
    const out = await this.request(`/v1/hook/${name}`, { ...payload, session }, timeoutMs);
    return out.context || "";
  }
}

function text(content) {
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    return content
      .map((p) => (typeof p === "string" ? p : p && p.type === "text" ? p.text : ""))
      .join("");
  }
  return "";
}

// The last user message and the assistant replies after it, from agent_end's messages.
export function lastTurn(messages = []) {
  let u = -1;
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i] && messages[i].role === "user") {
      u = i;
      break;
    }
  }
  if (u < 0) return { user: "", assistant: "" };
  const assistant = messages
    .slice(u + 1)
    .filter((m) => m && m.role === "assistant")
    .map((m) => text(m.content))
    .filter(Boolean)
    .join("\n");
  return { user: text(messages[u].content), assistant };
}

export function register(api) {
  const config = api.pluginConfig || {};
  const daemon = new ArchiveDaemon(archiveHome(config));
  const log = api.logger || console;

  for (const spec of TOOLS) {
    api.registerTool(
      (ctx) => ({
        name: spec.name,
        label: spec.name,
        description: spec.description,
        parameters: spec.parameters,
        async execute(_toolCallId, params) {
          let out;
          try {
            out = await daemon.call(sessionKey(ctx), spec.name, params);
          } catch (err) {
            out = `error: ${err.message}`;
          }
          return { content: [{ type: "text", text: out }], details: {} };
        },
      }),
      { names: [spec.name] },
    );
  }

  if (config.autoRecall !== false) {
    api.on("before_prompt_build", async (event, ctx) => {
      const prompt = event && typeof event.prompt === "string" ? event.prompt : "";
      try {
        const context = await daemon.event(sessionKey(ctx), "prompt", {
          prompt,
          fresh: true,
          log: false,
          max_chars: MAX_CHARS,
        });
        return context ? { prependContext: context } : undefined;
      } catch (err) {
        log.warn?.(`archive: no memory for this prompt (${err.message})`);
        return undefined;
      }
    });
  }

  if (config.logTurns !== false) {
    api.on("agent_end", async (event, ctx) => {
      const turn = lastTurn((event && event.messages) || []);
      if (!turn.user && !turn.assistant) return;
      try {
        await daemon.event(sessionKey(ctx), "turn", turn);
      } catch (err) {
        log.warn?.(`archive: turn not logged (${err.message})`);
      }
    });
  }

  api.on("session_end", async (_event, ctx) => {
    try {
      await daemon.event(sessionKey(ctx), "session_end", { reason: "end" });
    } catch {
      // daemon down: nothing to close
    }
  });
}

// Same shape definePluginEntry() takes (id, name, description, kind, configSchema, register).
export default {
  id: "archive-memory",
  name: "Archive memory",
  description: "Archive three-tier memory: one long-term graph for all agents, task memory, code memos.",
  kind: "memory",
  configSchema: JSON.parse(readFileSync(new URL("./openclaw.plugin.json", import.meta.url), "utf8"))
    .configSchema,
  register,
};
