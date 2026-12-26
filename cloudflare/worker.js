import { Container, getContainer } from "@cloudflare/containers";

const SECRETS = ["KV_REST_API_URL", "KV_REST_API_TOKEN", "TG_API_ID", "TG_API_HASH", "LOGIN_KEY",
  "CRON_SECRET", "BOT_SETUP_KEY", "PLAN_PASSWORD", "TG_CHANNEL", "SITE_URL"];

export class Dashboard extends Container {
  defaultPort = 8080;
  sleepAfter = "20m"; // har daqiqalik cron uni uxlatmaydi
  envVars = Object.fromEntries(SECRETS.filter((k) => this.env[k]).map((k) => [k, String(this.env[k])]));
}

const WAIT = `<!doctype html><html lang="uz"><meta charset="utf-8"><meta http-equiv="refresh" content="5">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Ishga tushmoqda</title>
<body style="font:18px system-ui;display:grid;place-items:center;min-height:90vh;background:#0a1020;color:#e6ebf1">
<p>Sayt ishga tushmoqda, sahifa 5 soniyada o'zi yangilanadi.</p></body></html>`;

export default {
  async fetch(request, env) {
    try {
      // Bitta nusxa: Telegram sessiyasi faqat bir joydan ishlatilishi kerak.
      return await getContainer(env.DASHBOARD).fetch(request);
    } catch (error) {
      console.error("container", error?.name);
      return new Response(WAIT, { status: 503, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } });
    }
  },
  async scheduled(_event, env) {
    const response = await getContainer(env.DASHBOARD).fetch(new Request("http://container/healthz"));
    console.log("health", response.status, await response.text());
  },
};
