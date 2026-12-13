// 即時帳戶代理（公開唯讀）：portfolio 總值 + 持倉 + 委託，主帳戶地址為公開資訊，不需簽名
// 請改成你的主帳戶地址：設定環境變數 HL_USER_ADDRESS（公開唯讀，不需簽名）
const USER = process.env.HL_USER_ADDRESS || "0xYOUR_MAIN_ADDRESS";
async function info(body) {
  const r = await fetch("https://api.hyperliquid.xyz/info", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return r.json();
}
module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  try {
    const [pf, ch, oo] = await Promise.all([
      info({ type: "portfolio", user: USER }),
      info({ type: "clearinghouseState", user: USER }),
      info({ type: "openOrders", user: USER }),
    ]);
    const dd = Object.fromEntries(pf || []);
    const hist = (dd.allTime || {}).accountValueHistory || [];
    const equity = hist.length ? Number(hist[hist.length - 1][1]) : null;
    const positions = ((ch && ch.assetPositions) || [])
      .map((p) => p.position)
      .filter((p) => p && Number(p.szi) !== 0)
      .map((p) => ({ coin: p.coin, szi: p.szi, entryPx: p.entryPx }));
    const orders = (oo || []).map((o) => ({
      coin: o.coin,
      side: o.side,
      limitPx: o.limitPx,
      sz: o.sz,
      oid: o.oid,
    }));
    return res.status(200).json({ equity, flat: positions.length === 0, positions, orders });
  } catch (e) {
    return res.status(502).json({ error: String((e && e.message) || e) });
  }
};
