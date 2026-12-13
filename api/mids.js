// 即時報價代理：回傳 allMids（可選 dex，如 xyz）
module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  const dex = (req.query && req.query.dex) || "";
  const body = { type: "allMids" };
  if (dex) body.dex = String(dex);
  try {
    const r = await fetch("https://api.hyperliquid.xyz/info", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const j = await r.json();
    return res.status(200).json(j);
  } catch (e) {
    return res.status(502).json({ error: String((e && e.message) || e) });
  }
};
