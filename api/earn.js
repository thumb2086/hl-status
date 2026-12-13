// Earn 供應代理（公開唯讀）：主帳戶 Earn 供應值 + USDC 池年化，主帳戶地址為公開資訊，不需簽名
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
function token0State(x) {
  if (Array.isArray(x)) {
    const hit = x.find((e) => Array.isArray(e) && String(e[0]) === "0");
    return hit ? hit[1] : null;
  }
  if (x && typeof x === "object") return x["0"] || x[0] || null;
  return null;
}
module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  try {
    const [userState, reserves] = await Promise.all([
      info({ type: "borrowLendUserState", user: USER }),
      info({ type: "allBorrowLendReserveStates" }),
    ]);
    const supply = (((token0State(userState && userState.tokenToState) || {}).supply) || {});
    const reserve0 = token0State(reserves) || {};
    const suppliedValue = Number(supply.value);
    const basis = Number(supply.basis);
    const apy = Number(reserve0.supplyYearlyRate) * 100;
    if (!isFinite(suppliedValue) || !isFinite(basis) || !isFinite(apy)) {
      return res.status(502).json({ error: "bad upstream" });
    }
    return res.status(200).json({ suppliedValue, basis, apy, ts: Date.now() });
  } catch (e) {
    return res.status(502).json({ error: String((e && e.message) || e) });
  }
};
