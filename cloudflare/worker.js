// Bepul Cloudflare Worker: saytni Vercel'dan o'tkazib beradi va yangi obunachi haqida ochiq sahifalarga darhol signal beradi.
// Hisob-kitob Vercel'da qoladi. Bu yerda maxfiy kalit ham, ism ham saqlanmaydi: signal faqat "yangi harakat bor" degani,
// sahifa tafsilotni /api/door dan o'zi so'raydi.
import { DurableObject } from "cloudflare:workers";

export class Live extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    // "ping" ga obyektni uyg'otmasdan javob beriladi (bepul limit sarflanmaydi).
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));
  }
  async fetch() {
    if (this.ctx.getWebSockets().length >= 200) return new Response("Joy yo'q", { status: 503 });
    const [client, server] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(server);
    return new Response(null, { status: 101, webSocket: client });
  }
  webSocketMessage() {}
  webSocketClose(ws, code) {
    try { ws.close(code === 1005 || code === 1006 ? 1000 : code); } catch {}
  }
  announce() {
    for (const ws of this.ctx.getWebSockets()) try { ws.send("new"); } catch {}
  }
}

export default {
  // Har 20 daqiqada: saytni hech kim ochmasa ham Vercel yangi ma'lumotni yig'ib qo'yadi.
  async scheduled(event, env) {
    const reply = await fetch(new URL("/api/analyze", env.ORIGIN));
    await reply.body?.cancel();
    if (!reply.ok) throw new Error(`Yangilanmadi: ${reply.status}`);
  },
  async fetch(request, env, ctx) {
    const url = new URL(request.url), hub = env.LIVE.get(env.LIVE.idFromName("door"));
    if (url.pathname === "/live") {
      if (request.headers.get("Upgrade") !== "websocket") return new Response("WebSocket kerak", { status: 426 });
      if (request.headers.get("Origin") !== url.origin) return new Response("Ruxsat yo'q", { status: 403 });
      return hub.fetch(request);
    }
    const origin = new URL(env.ORIGIN), target = new URL(url.pathname + url.search, origin);
    const reply = await fetch(new Request(target, request), { redirect: "manual" });
    // Telegram xabarini Vercel tekshiradi (maxfiy sarlavha bilan); u qabul qilsagina signal ketadi.
    if (request.method === "POST" && url.pathname === "/api/bot" && reply.ok) {
      const answer = await reply.clone().json().catch(() => ({}));
      if (answer.action === "join" || answer.action === "leave") ctx.waitUntil(hub.announce());
    }
    const out = new Response(reply.body, reply), to = out.headers.get("Location");
    if (to && new URL(to, target).origin === origin.origin) {
      const back = new URL(to, target);
      out.headers.set("Location", back.pathname + back.search + back.hash);
    }
    if (url.pathname === "/api/door") out.headers.set("X-Live", "1");
    return out;
  },
};
