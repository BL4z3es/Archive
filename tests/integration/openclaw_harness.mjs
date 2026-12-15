// Drives plugins/openclaw/index.js with a fake OpenClaw api (tests/integration/test_adapters.py).
const plugin = (await import(process.argv[2])).default;
const tools = {};
const hooks = {};
const api = {
  pluginConfig: {},
  logger: { warn: () => {} },
  registerTool: (factory, opts) => { tools[opts.names[0]] = factory; },
  on: (name, fn) => { hooks[name] = fn; },
};
plugin.register(api);
const ctx = { sessionKey: "s1", agentId: "main" };
const call = async (name, params) =>
  (await tools[name](ctx).execute("t1", params)).content[0].text;
const out = { kind: plugin.kind, tools: Object.keys(tools).length };
out.remember = await call("memory_remember", { label: "Lidar drift", text: "2 cm per boot", kind: "fact" });
out.start = await call("task_start", { title: "Fix lidar drift" });
out.prompt = await hooks.before_prompt_build({ prompt: "lidar drift" }, ctx);
await hooks.agent_end({ messages: [
  { role: "user", content: "how big is the drift?" },
  { role: "assistant", content: [{ type: "text", text: "About 2 cm per boot." }] },
] }, ctx);
out.episodes = await call("ltm_episodes", { limit: 10 });
await hooks.session_end({}, ctx);
out.after = await call("task_context", {});
console.log(JSON.stringify(out));
