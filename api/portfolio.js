// 組合總值代理（公開唯讀）：allTime 帳戶總值 + 累計盈虧，主帳戶地址為公開資訊，不需簽名
// 請改成你的主帳戶地址：設定環境變數 HL_USER_ADDRESS（公開唯讀，不需簽名）
const USER = process.env.HL_USER_ADDRESS || "0xYOUR_MAIN_ADDRESS";
const TTL = 20000;
let CACHE = null;
async function info(body) {
  const r = await fetch("https://api.hyperliquid.xyz/info", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return r.json();
}
module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "public, max-age=20, s-maxage=20, stale-while-revalidate=20");
  try {
    if (CACHE && Date.now() - CACHE.at < TTL) return res.status(200).json(CACHE.data);
    const pf = await info({ type: "portfolio", user: USER });
    const dd = Array.isArray(pf) ? Object.fromEntries(pf) : (pf && typeof pf === "object" ? pf : {});
    const allTime = dd.allTime || {};
    const eqHist = allTime.accountValueHistory || [];
    const pnlHist = allTime.pnlHistory || [];
    const equity = eqHist.length ? Number(eqHist[eqHist.length - 1][1]) : NaN;
    const allTimePnl = pnlHist.length ? Number(pnlHist[pnlHist.length - 1][1]) : NaN;
    if (!isFinite(equity) || !isFinite(allTimePnl)) {
      return res.status(502).json({ error: "bad upstream" });
    }
    const data = { equity, allTimePnl, ts: Date.now() };
    CACHE = { at: data.ts, data };
    return res.status(200).json(data);
  } catch (e) {
    return res.status(502).json({ error: String((e && e.message) || e) });
  }
};
