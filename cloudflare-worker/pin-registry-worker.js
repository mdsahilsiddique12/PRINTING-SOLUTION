/**
 * TrayBeam 6-Digit Café PIN Registry — Cloudflare Worker
 * Routes to bind in Cloudflare Dashboard -> Workers Routes:
 *   - traybeam.in/api/register-pin
 *   - traybeam.in/api/resolve-pin
 *
 * KV Binding name: TRAYBEAM_PINS
 * Free tier: 100,000 requests/day ($0 cost). Files NEVER touch this Worker!
 */

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
};

function jsonResp(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      ...CORS_HEADERS,
    },
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (request.method === "OPTIONS" && (url.pathname === "/api/register-pin" || url.pathname === "/api/resolve-pin")) {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    // 1. Desktop app registers / updates its 6-digit PIN -> live HTTPS tunnel URL
    if (url.pathname === "/api/register-pin" && request.method === "POST") {
      let body;
      try {
        body = await request.json();
      } catch {
        return jsonResp({ ok: false, error: "Invalid JSON body" }, 400);
      }

      const pin = String(body.pin || "").trim();
      const org_id = String(body.org_id || "").trim();
      const secret = String(body.secret || "").trim();
      const cafe_name = String(body.cafe_name || "TrayBeam Café").trim().slice(0, 64);
      const city = String(body.city || "").trim().slice(0, 48);
      const tunnel_url = String(body.tunnel_url || "").trim().replace(/\/+$/, "");

      if (!/^\d{6}$/.test(pin) || !org_id || secret.length < 16 || !tunnel_url.startsWith("https://")) {
        return jsonResp({ ok: false, error: "Missing or invalid required fields" }, 400);
      }

      const existing = await env.TRAYBEAM_PINS.get(`pin:${pin}`, { type: "json" });
      if (existing && existing.secret !== secret) {
        return jsonResp({ ok: false, error: "PIN already registered to another café" }, 403);
      }

      await env.TRAYBEAM_PINS.put(
        `pin:${pin}`,
        JSON.stringify({
          pin,
          org_id,
          secret,
          cafe_name,
          city,
          tunnel_url,
          updated_at: Date.now(),
        })
      );

      return jsonResp({
        ok: true,
        pin,
        qr_url: `https://traybeam.in/app/?pin=${encodeURIComponent(pin)}`,
      });
    }

    // 2. Customer PWA resolves a 6-digit PIN -> Café Name & live upload tunnel URL
    if (url.pathname === "/api/resolve-pin" && request.method === "GET") {
      const pin = String(url.searchParams.get("pin") || "").replace(/\D+/g, "").slice(0, 6);
      if (!/^\d{6}$/.test(pin)) {
        return jsonResp({ ok: false, error: "Invalid 6-digit Café PIN" }, 400);
      }

      const data = await env.TRAYBEAM_PINS.get(`pin:${pin}`, { type: "json" });
      if (!data) {
        return jsonResp({ ok: false, error: "Café PIN not found" }, 404);
      }

      // NEVER expose the café's secret token!
      return jsonResp({
        ok: true,
        pin: data.pin,
        cafe_name: data.cafe_name,
        city: data.city || "",
        tunnel_url: data.tunnel_url,
        updated_at: data.updated_at || 0,
      });
    }

    return fetch(request);
  },
};
