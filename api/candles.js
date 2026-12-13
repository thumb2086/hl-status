// 代理 Hyperliquid K 線（避免瀏覽器 CORS），回傳最近約 48 根
module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  const raw = String((req.query && req.query.coin) || "ETH").toUpperCase().replace(/[^A-Z0-9]/g, "");
  const coin = raw.endsWith("USDC") ? raw.slice(0, -4) : raw;
  const interval = (req.query && req.query.interval) || "15m";
  const end = Date.now();
  try {
    const r = await fetch("https://api.hyperliquid.xyz/info", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ type: "candleSnapshot", req: { coin, interval, startTime: end - 12 * 3600 * 1000, endTime: end } }),
    });
    const j = await r.json();
    if (!Array.isArray(j)) return res.status(502).json({ error: "bad upstream" });
    return res.status(200).json(j.slice(-48));
  } catch (e) {
    return res.status(502).json({ error: String((e && e.message) || e) });
  }
};
