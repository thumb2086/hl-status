# -*- coding: utf-8 -*-
"""Hyperliquid API 下單腳本（本機自架通道）。

私鑰只從環境變數 HYPERLIQUID_AGENT_PRIVATE_KEY 讀取（agent 私鑰）。
主帳戶地址從環境變數 HYPERLIQUID_MAIN_ADDRESS 讀取（公開唯讀資訊）。
程式碼與輸出都不印出私鑰。
用法：
  python hl_api_trade.py info
  python hl_api_trade.py place --coin ETH --side sell --size 0.0074 --price 1480 --tp 1442 --sl 1502 --leverage 5 [--type market]
  python hl_api_trade.py cancel --coin ETH --oid 123456789
  python hl_api_trade.py close --coin ETH --side buy --size 0.0074
  python hl_api_trade.py leverage --coin ETH --leverage 10 --cross false
  python hl_api_trade.py roundtrip-test
"""
import argparse, json, os, sys, time, urllib.request
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

# 請改成你的主帳戶地址：設定環境變數 HYPERLIQUID_MAIN_ADDRESS
MASTER = os.environ.get("HYPERLIQUID_MAIN_ADDRESS") or "0xYOUR_MAIN_ADDRESS"
API = "https://api.hyperliquid.xyz/info"

def post(body):
    req = urllib.request.Request(API, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())

def get_exchange():
    key = (os.environ.get("HYPERLIQUID_AGENT_PRIVATE_KEY") or "").strip()
    if not key:
        raise RuntimeError("NO_KEY_IN_ENV: 請設定環境變數 HYPERLIQUID_AGENT_PRIVATE_KEY（agent 私鑰，絕不寫進程式或版控）")
    if not key.startswith("0x"):
        key = "0x" + key
    from eth_account import Account
    from hyperliquid.exchange import Exchange
    from hyperliquid.info import Info
    from hyperliquid.utils import constants
    acct = Account.from_key(key)
    info = Info(constants.MAINNET_API_URL, skip_ws=True)
    exch = Exchange(acct, constants.MAINNET_API_URL, account_address=MASTER)
    return acct, info, exch

def sz_decimals(info, coin):
    meta = info.meta()
    for u in meta.get("universe", []):
        if u.get("name") == coin:
            return int(u.get("szDecimals", 2))
    return 2

def round_sz(sz, dec):
    q = Decimal(1).scaleb(-dec)
    return float(Decimal(str(sz)).quantize(q, rounding=ROUND_DOWN))

def round_px(px, dec, places=None):
    if places is None:
        places = max(0, 6 - dec)
    q = Decimal(1).scaleb(-places) if places else Decimal("1")
    return float(Decimal(str(px)).quantize(q, rounding=ROUND_HALF_UP))

# 主要幣種的價格 tick 小數位（實測：BTC 1、ETH 0.1、SOL 0.01、HYPE 0.001）
TICK_PLACES = {"BTC": 0, "ETH": 1, "SOL": 2, "HYPE": 3}

def tick_decimals(info, coin):
    if coin in TICK_PLACES:
        return TICK_PLACES[coin]
    dec = sz_decimals(info, coin)
    try:
        book = post({"type": "l2Book", "coin": coin})
        prices = []
        for side in book.get("levels", []):
            for lv in side[:8]:
                prices.append(Decimal(str(lv.get("px", "0"))))
        prices = sorted(set(p for p in prices if p > 0))
        import math
        diffs = []
        for a, b in zip(prices, prices[1:]):
            d = int((b - a) * (10 ** 8))
            if d > 0:
                diffs.append(d)
        if diffs:
            g = diffs[0]
            for d in diffs[1:]:
                g = math.gcd(g, d)
            if g > 0:
                tick = Decimal(g).scaleb(-8)
                places = max(0, -tick.normalize().as_tuple().exponent) if tick == tick.normalize() else 0
                return int(places)
    except Exception:
        pass
    return max(0, 6 - dec)

def parse_status(resp):
    out = {"raw_status_type": None, "oid": None, "error": None}
    try:
        st = resp["response"]["data"]["statuses"][0]
        if isinstance(st, dict) and "resting" in st:
            out["raw_status_type"] = "resting"; out["oid"] = st["resting"].get("oid")
        elif isinstance(st, dict) and "filled" in st:
            out["raw_status_type"] = "filled"; out["oid"] = st["filled"].get("oid")
        elif isinstance(st, dict) and "error" in st:
            out["raw_status_type"] = "error"; out["error"] = st["error"]
        else:
            out["raw_status_type"] = str(st)[:120]
    except Exception:
        out["raw_status_type"] = "unparsed"
    return out

def cmd_info(args):
    acct, info, exch = get_exchange()
    print("AGENT_ADDRESS=" + acct.address)
    state = info.user_state(MASTER)
    ms = state.get("marginSummary", {})
    print("ACCOUNT_VALUE=%s TOTAL_MARGIN_USED=%s WITHDRAWABLE=%s" % (ms.get("accountValue"), ms.get("totalMarginUsed"), ms.get("withdrawable")))
    for p in state.get("assetPositions") or []:
        pos = p.get("position", {})
        print("POS coin=%s szi=%s entry=%s uPnl=%s lev=%s" % (pos.get("coin"), pos.get("szi"), pos.get("entryPx"), pos.get("unrealizedPnl"), pos.get("leverage")))
    orders = post({"type": "openOrders", "user": MASTER})
    print("OPEN_ORDERS_COUNT=" + str(len(orders) if isinstance(orders, list) else -1))
    try:
        lend = post({"type": "borrowLendUserState", "user": MASTER})
        print("LEND_STATE=" + json.dumps(lend)[:300])
    except Exception as e:
        print("LEND_STATE_ERR=" + str(e)[:120])
    if isinstance(orders, list):
        for o in orders[:12]:
            print("ORDER oid=%s coin=%s side=%s limitPx=%s sz=%s" % (o.get("oid"), o.get("coin"), o.get("side"), o.get("limitPx"), o.get("sz")))

def cmd_place(args):
    acct, info, exch = get_exchange()
    coin = args.coin.upper()
    is_buy = args.side.lower() == "buy"
    dec = sz_decimals(info, coin)
    sz = round_sz(args.size, dec)
    if args.leverage:
        r = exch.update_leverage(int(args.leverage), coin, is_cross=(args.cross.lower() == "true"))
        print("LEVERAGE_RESP=" + json.dumps(r)[:200])
    mids = info.all_mids()
    mid = float(mids.get(coin, 0) or 0)
    if args.type == "market":
        resp = exch.market_open(coin, is_buy, sz, slippage=0.03)
        st = parse_status(resp)
        print("ORDER coin=%s side=%s type=market sz=%s mid=%s status=%s oid=%s err=%s" % (coin, args.side, sz, mid, st["raw_status_type"], st["oid"], st["error"]))
    else:
        px = round_px(args.price, dec, tick_decimals(info, coin))
        resp = exch.order(coin, is_buy, sz, px, {"limit": {"tif": args.tif.capitalize() if args.tif.lower() in ("gtc", "ioc", "alo") else "Gtc"}})
        st = parse_status(resp)
        print("ORDER coin=%s side=%s type=limit px=%s sz=%s mid=%s status=%s oid=%s err=%s" % (coin, args.side, px, sz, mid, st["raw_status_type"], st["oid"], st["error"]))
        if st["error"]:
            print("RESULT=ORDER_FAILED")
            return
    # 止盈止損：優先以官方 grouping(positionTpsl) 一次附掛觸發對（借 Chainstack 作法）；
    # 觸發限價往遠離方向偏置 5% 避免跳空掛單；失敗自動退回分送兩張 standalone。
    if args.tp or args.sl:
        close_buy = not is_buy
        grouped_ok = False
        try:
            from hyperliquid.utils.signing import OrderType as HLOrderType
            legs = []
            if args.tp:
                legs.append(("tp", round_px(args.tp, dec, tick_decimals(info, coin))))
            if args.sl:
                legs.append(("sl", round_px(args.sl, dec, tick_decimals(info, coin))))
            reqs = []
            for kind, trg in legs:
                bias = 1.05 if close_buy else 0.95
                lpx = round_px(trg * bias, dec, tick_decimals(info, coin))
                reqs.append({"coin": coin, "is_buy": close_buy, "sz": sz, "limit_px": lpx, "order_type": HLOrderType({"trigger": {"triggerPx": trg, "isMarket": True, "tpsl": kind}}), "reduce_only": True})
            r = exch.bulk_orders(reqs, grouping="positionTpsl")
            statuses = (((r or {}).get("response") or {}).get("data") or {}).get("statuses") or []
            ok = bool(r) and r.get("status") == "ok" and len(statuses) == len(reqs) and all(not (isinstance(s, dict) and "error" in s) and not (isinstance(s, str) and s.lower().startswith("error")) for s in statuses)
            for (kind, trg), s in zip(legs, statuses):
                if isinstance(s, dict):
                    oid = (s.get("resting") or s.get("filled") or {}).get("oid")
                    serr = s.get("error")
                else:
                    oid, serr = None, (s if isinstance(s, str) and s.lower().startswith("error") else None)
                print("GROUPED_%s coin=%s trigger=%s oid=%s err=%s" % (kind.upper(), coin, trg, oid, serr))
            if ok:
                grouped_ok = True
                print("GROUPED_OK")
            else:
                print("GROUPED_REJECTED resp=%s" % (json.dumps(r)[:300],))
        except Exception as e:
            print("GROUPED_FAILED %s: %s" % (type(e).__name__, str(e)[:200]))
        if grouped_ok:
            print("RESULT=PLACED")
            return
        print("FALLBACK_STANDALONE_TPSL")
        if args.tp:
            tp = round_px(args.tp, dec, tick_decimals(info, coin))
            try:
                r = exch.order(coin, close_buy, sz, tp, {"trigger": {"triggerPx": tp, "isMarket": True, "tpsl": "tp"}}, reduce_only=True)
                s = parse_status(r)
                print("TP coin=%s trigger=%s status=%s oid=%s err=%s" % (coin, tp, s["raw_status_type"], s["oid"], s["error"]))
            except Exception as e:
                print("TP_FAILED %s: %s" % (type(e).__name__, str(e)[:200]))
        if args.sl:
            sl = round_px(args.sl, dec, tick_decimals(info, coin))
            try:
                r = exch.order(coin, close_buy, sz, sl, {"trigger": {"triggerPx": sl, "isMarket": True, "tpsl": "sl"}}, reduce_only=True)
                s = parse_status(r)
                print("SL coin=%s trigger=%s status=%s oid=%s err=%s" % (coin, sl, s["raw_status_type"], s["oid"], s["error"]))
            except Exception as e:
                print("SL_FAILED %s: %s" % (type(e).__name__, str(e)[:200]))
    print("RESULT=PLACED")

def cmd_cancel(args):
    acct, info, exch = get_exchange()
    r = exch.cancel(args.coin.upper(), int(args.oid))
    print("CANCEL_RESP=" + json.dumps(r)[:300])
    print("RESULT=CANCEL_SENT")

def cmd_close(args):
    acct, info, exch = get_exchange()
    coin = args.coin.upper()
    is_buy = args.side.lower() == "buy"  # 平倉方向：買入平空 / 賣出平多
    dec = sz_decimals(info, coin)
    sz = round_sz(args.size, dec)
    mid = float(info.all_mids().get(coin, 0) or 0)
    px = round_px(mid * (1.03 if is_buy else 0.97), dec, tick_decimals(info, coin))
    resp = exch.order(coin, is_buy, sz, px, {"limit": {"tif": "Ioc"}}, reduce_only=True)
    st = parse_status(resp)
    print("CLOSE coin=%s side=%s sz=%s limitPx=%s status=%s oid=%s err=%s" % (coin, args.side, sz, px, st["raw_status_type"], st["oid"], st["error"]))
    print("RESULT=CLOSE_SENT")

def cmd_trigger(args):
    acct, info, exch = get_exchange()
    coin = args.coin.upper()
    is_buy = args.side.lower() == "buy"  # 平倉方向：買入平空 / 賣出平多
    dec = sz_decimals(info, coin)
    sz = round_sz(args.size, dec)
    tp = round_px(args.trigger, dec, tick_decimals(info, coin))
    resp = exch.order(coin, is_buy, sz, tp, {"trigger": {"triggerPx": tp, "isMarket": True, "tpsl": args.tpsl}}, reduce_only=True)
    st = parse_status(resp)
    print("TRIGGER coin=%s side=%s tpsl=%s triggerPx=%s sz=%s status=%s oid=%s err=%s" % (coin, args.side, args.tpsl, tp, sz, st["raw_status_type"], st["oid"], st["error"]))
    print("RESULT=TRIGGER_SENT")

def cmd_leverage(args):
    acct, info, exch = get_exchange()
    r = exch.update_leverage(int(args.leverage), args.coin.upper(), is_cross=(args.cross.lower() == "true"))
    print("LEVERAGE_RESP=" + json.dumps(r)[:300])
    print("RESULT=LEVERAGE_SET")

def cmd_lend(args):
    # Earn 借貸池操作（HIP-2 borrowLend L1 動作，agent 簽名）：supply 存入 / withdraw 提款
    acct, info, exch = get_exchange()
    from hyperliquid.utils.signing import sign_l1_action
    action = {"type": "borrowLend", "operation": args.op, "token": args.token}
    if args.amount:
        action["amount"] = str(args.amount)
    nonce = int(time.time() * 1000)
    sig = sign_l1_action(acct, action, None, nonce, None, True)
    r = exch._post_action(action, sig, nonce)
    print("LEND_RESP=" + json.dumps(r)[:400])
    print("RESULT=LEND_SENT")

def cmd_roundtrip(args):
    acct, info, exch = get_exchange()
    mid = float(info.all_mids()["ETH"])
    px = round_px(mid * 1.10, sz_decimals(info, "ETH"), tick_decimals(info, "ETH"))
    sz = 0.0074
    resp = exch.order("ETH", False, sz, px, {"limit": {"tif": "Gtc"}})
    st = parse_status(resp)
    print("TEST_ORDER status=%s oid=%s err=%s px=%s" % (st["raw_status_type"], st["oid"], st["error"], px))
    if not st["oid"]:
        print("RESULT=ROUNDTRIP_FAILED"); return
    r = exch.cancel("ETH", int(st["oid"]))
    print("CANCEL_RESP=" + json.dumps(r)[:200])
    orders = post({"type": "openOrders", "user": MASTER})
    oids = [o.get("oid") for o in orders] if isinstance(orders, list) else []
    print("OID_GONE=" + str(int(st["oid"]) not in oids) + " OPEN_COUNT=" + str(len(oids)))
    print("RESULT=ROUNDTRIP_OK")

def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info")
    pp = sub.add_parser("place")
    pp.add_argument("--coin", required=True); pp.add_argument("--side", required=True, choices=["buy", "sell"])
    pp.add_argument("--size", required=True, type=float); pp.add_argument("--price", type=float, default=0)
    pp.add_argument("--type", default="limit", choices=["limit", "market"]); pp.add_argument("--tif", default="Gtc")
    pp.add_argument("--tp", type=float, default=0); pp.add_argument("--sl", type=float, default=0)
    pp.add_argument("--leverage", type=int, default=0); pp.add_argument("--cross", default="false")
    pc = sub.add_parser("cancel"); pc.add_argument("--coin", required=True); pc.add_argument("--oid", required=True)
    pcl = sub.add_parser("close"); pcl.add_argument("--coin", required=True); pcl.add_argument("--side", required=True, choices=["buy", "sell"]); pcl.add_argument("--size", required=True, type=float)
    pl = sub.add_parser("leverage"); pl.add_argument("--coin", required=True); pl.add_argument("--leverage", required=True, type=int); pl.add_argument("--cross", default="false")
    pt = sub.add_parser("trigger"); pt.add_argument("--coin", required=True); pt.add_argument("--side", required=True, choices=["buy", "sell"]); pt.add_argument("--size", required=True, type=float); pt.add_argument("--trigger", required=True, type=float); pt.add_argument("--tpsl", required=True, choices=["tp", "sl"])
    plend = sub.add_parser("lend"); plend.add_argument("--op", required=True, choices=["supply", "withdraw", "repay", "borrow"]); plend.add_argument("--amount", default=""); plend.add_argument("--token", type=int, default=0)
    sub.add_parser("roundtrip-test")
    args = p.parse_args()
    fn = {"info": cmd_info, "place": cmd_place, "cancel": cmd_cancel, "close": cmd_close, "trigger": cmd_trigger, "leverage": cmd_leverage, "lend": cmd_lend, "roundtrip-test": cmd_roundtrip}[args.cmd]
    fn(args)

if __name__ == "__main__":
    main()
