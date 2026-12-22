#!/usr/bin/env python3
"""JR北海道 各駅運行情報を見て、遅延・運休を LINE に通知する。

設定は settings.json（スマホの設定画面 index.html から編集）。

動き方
  MODE=loop（定期実行）: 設定した時間帯の間ずっと動き続け、各条件の間隔ごとに確認。
                         時間帯が近くになければすぐ終了。最長 LOOP_MAX_MIN 分で終了。
  MODE=once（今すぐチェック）: 有効な条件をすべて今すぐ1回確認し、結果を必ず LINE に送る。

環境変数
  LINE_CHANNEL_ACCESS_TOKEN / LINE_USER_ID  （必須）
  MODE           loop / once（既定 loop）
  LOOP_MAX_MIN   ループの最長時間（分）。既定 340
  LOOKAHEAD_MIN  この分数以内に始まる時間帯があれば待機する。既定 40
  SETTINGS_FROM_GIT  "1" なら実行中も最新の settings.json を GitHub から読み直す
  DRY_RUN        "1" なら LINE に送らず表示だけ
  NOW_OVERRIDE   テスト用 "2026-12-10T06:30"
  JSON_DIR       テスト用：{id}_core.json / {id}_now.json を置いたフォルダ
"""

import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(HERE, "settings.json")
STATE_FILE = os.path.join(HERE, "state.json")
JST = timezone(timedelta(hours=9))
BASE = "https://www3.jrhokkaido.co.jp/webunkou/json/timetable"
PAGE = "https://www3.jrhokkaido.co.jp/webunkou/timetable.html?id={}"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

# 手稲〜札幌間の駅（JR北海道の駅ID）
STATIONS = {
    "手稲": "085",
    "稲積公園": "086",
    "発寒": "087",
    "発寒中央": "088",
    "琴似": "089",
    "桑園": "090",
    "札幌": "091",
}

DAY_NAMES = "日月火水木金土"
FAIL_ALERT_AFTER = 3  # 連続でこの回数取得に失敗したら知らせる

_clock_offset = None


def now_jst():
    global _clock_offset
    ov = os.environ.get("NOW_OVERRIDE")
    if ov:
        if _clock_offset is None:
            target = datetime.fromisoformat(ov).replace(tzinfo=JST)
            _clock_offset = target - datetime.now(JST)
        return datetime.now(JST) + _clock_offset
    return datetime.now(JST)


def env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


# ---------- 設定 ----------

_last_settings = None


def load_settings():
    """settings.json を読む。SETTINGS_FROM_GIT=1 なら GitHub 上の最新版を読む。"""
    global _last_settings
    text = None
    if os.environ.get("SETTINGS_FROM_GIT") == "1":
        branch = os.environ.get("GITHUB_REF_NAME", "main")
        try:
            subprocess.run(
                ["git", "fetch", "-q", "origin", branch],
                cwd=HERE, check=True, timeout=30,
            )
            text = subprocess.run(
                ["git", "show", f"origin/{branch}:settings.json"],
                cwd=HERE, check=True, capture_output=True, timeout=30,
            ).stdout.decode("utf-8")
        except Exception as e:
            print("設定の再読込に失敗（前回の設定を使用）:", e, file=sys.stderr)
    if text is None and _last_settings is None:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            text = f.read()
    if text is not None:
        try:
            _last_settings = json.loads(text)
        except json.JSONDecodeError as e:
            print("settings.json の形式エラー:", e, file=sys.stderr)
    return _last_settings or {"rules": []}


def hm(s):
    h, m = map(int, s.split(":"))
    return h * 60 + m


def rule_active(rule, now):
    if not rule.get("enabled", True):
        return False
    if (now.weekday() + 1) % 7 not in rule.get("days", []):  # 0=日〜6=土
        return False
    cur = now.hour * 60 + now.minute
    start, end = hm(rule["start"]), hm(rule["end"])
    if start <= end:
        return start <= cur <= end
    return cur >= start or cur <= end  # 日付をまたぐ時間帯


def minutes_until_start(rule, now):
    """今日これから始まる時間帯までの分数（なければ None）。"""
    if not rule.get("enabled", True):
        return None
    if (now.weekday() + 1) % 7 not in rule.get("days", []):
        return None
    diff = hm(rule["start"]) - (now.hour * 60 + now.minute)
    return diff if diff > 0 else None


def rule_label(rule):
    return f"{rule.get('name') or '通知'}（{rule['station']}→{rule['direction']}）"


# ---------- データ取得・判定 ----------


def fetch_json(station_id, kind):
    d = os.environ.get("JSON_DIR")
    if d:
        with open(os.path.join(d, f"{station_id}_{kind}.json"), encoding="utf-8") as f:
            return json.load(f)
    req = urllib.request.Request(
        f"{BASE}/{kind}/{station_id}_{kind}.json?t={int(time.time())}",
        headers={
            "User-Agent": UA,
            "Referer": PAGE.format(station_id),
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Accept-Language": "ja,en;q=0.8",
            "Cache-Control": "no-cache",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        body = r.read().decode("utf-8-sig")
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        raise RuntimeError(f"JSONではない応答（アクセス制限の可能性）: {body[:150]!r}")


def train_dt(now, hhmm):
    h, m = map(int, hhmm.split(":"))
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if now.hour < 3 and h >= 20:  # 深夜0〜3時に前日夜の列車を見る場合
        day -= timedelta(days=1)
    return day + timedelta(hours=h, minutes=m)


def find_problems(rule, core, now_data, now, settings):
    min_delay = int(rule.get("minDelay", 5))
    before = timedelta(minutes=int(settings.get("windowBefore", 30)))
    after = timedelta(minutes=int(settings.get("windowAfter", 60)))
    status = {d["cbango"]: d for d in now_data.get("today", [])}
    out = []
    for block in core.get("today", {}).get("timetable", []):
        if block.get("homen") != rule["direction"]:
            continue
        for t in block.get("trains", []):
            dep = train_dt(now, t["shaTime"])
            if not (now - before <= dep <= now + after):
                continue
            d = status.get(t["cbango"])
            if not d:
                continue
            # tsuka: 0=この駅を通過済み（もう乗れない）、2=まだこの駅に来ていない
            # 出発駅を出たあとの遅れ・運休は関係ないので通知しない
            if d.get("tsuka") == 0:
                continue
            mark = d.get("unkouMark")
            chien = int(d.get("chien") or 0)
            detail = d.get("statusDetail", "")
            if mark == 0:
                kind = "運休"
            elif mark == 2:
                kind = "部分運休"
            elif (mark == 3 or d.get("runStatus", 0) != 0) and chien >= min_delay:
                kind, detail = f"{chien}分遅れ", ""
            else:
                continue
            out.append({
                "id": t["cbango"], "time": t["shaTime"],
                "name": t.get("typeText") or t.get("name", ""),
                "dest": t.get("shuEki", ""), "kind": kind, "chien": chien,
                "detail": "" if detail in ("", "─") else detail,
            })
    return sorted(out, key=lambda p: train_dt(now, p["time"]))


def format_problems(rule, problems, as_of):
    lines = [f"🚃 {rule_label(rule)}", as_of]
    for p in problems:
        s = f"・{p['time']}発 {p['name']}（{p['dest']}行）{p['kind']}"
        if p["detail"]:
            s += f"\n　{p['detail']}"
        lines.append(s)
    lines.append(PAGE.format(STATIONS[rule["station"]]))
    return "\n".join(lines)


# ---------- 状態（送信済みの記録） ----------


def load_state(today):
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            s = json.load(f)
        if s.get("date") == today:
            s.setdefault("sent", {})
            return s
    except (OSError, json.JSONDecodeError):
        pass
    return {"date": today, "sent": {}, "fetch_error_notified": False}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


def is_new(p, prev):
    """同じ内容は再送しない。遅れが10分以上増えたら再送。"""
    if prev is None:
        return True
    if "運休" in prev["kind"] or "運休" in p["kind"]:
        return prev["kind"] != p["kind"]
    return p["chien"] - prev["chien"] >= 10


# ---------- LINE ----------


def push_line(text):
    if os.environ.get("DRY_RUN") == "1":
        print("---- LINE（DRY_RUN）----\n" + text + "\n------------------------")
        return
    body = json.dumps({
        "to": os.environ["LINE_USER_ID"],
        "messages": [{"type": "text", "text": text[:4900]}],
    }).encode()
    req = urllib.request.Request(
        "https://api.line.me/v2/bot/message/push", data=body, method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {os.environ['LINE_CHANNEL_ACCESS_TOKEN']}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            print("LINE 送信:", r.status)
    except Exception as e:
        print("LINE 送信失敗:", e, file=sys.stderr)


# ---------- 実行 ----------


def run_once():
    """今すぐチェック：有効な条件をすべて確認し、結果を必ず送る。"""
    settings = load_settings()
    now = now_jst()
    rules = [r for r in settings.get("rules", []) if r.get("enabled", True)]
    if not rules:
        push_line("ℹ️ 有効な通知条件がありません。設定画面で追加してください。")
        return
    msgs = []
    for rule in rules:
        sid = STATIONS.get(rule["station"])
        if not sid:
            continue
        try:
            core, nowd = fetch_json(sid, "core"), fetch_json(sid, "now")
        except Exception as e:
            msgs.append(f"⚠️ {rule_label(rule)}\n取得失敗: {e}")
            continue
        probs = find_problems(rule, core, nowd, now, settings)
        if probs:
            msgs.append(format_problems(rule, probs, nowd.get("time", "")))
        else:
            msgs.append(f"✅ {rule_label(rule)}\n{nowd.get('time', '')}\n前後の列車に遅れ・運休はありません")
    push_line("【今すぐチェック】\n\n" + "\n\n".join(msgs))


def run_loop():
    started = time.monotonic()
    max_sec = env_int("LOOP_MAX_MIN", 340) * 60
    lookahead = env_int("LOOKAHEAD_MIN", 40)
    last_check = {}
    fails = 0
    state = load_state(now_jst().strftime("%Y-%m-%d"))
    next_reload = 0.0
    settings = None

    while time.monotonic() - started < max_sec:
        if time.monotonic() >= next_reload or settings is None:
            settings = load_settings()
            next_reload = time.monotonic() + 60
        now = now_jst()
        today = now.strftime("%Y-%m-%d")
        if state["date"] != today:
            state = {"date": today, "sent": {}, "fetch_error_notified": False}

        rules = [r for r in settings.get("rules", []) if r.get("id") and r.get("station") in STATIONS]
        active = [r for r in rules if rule_active(r, now)]

        if not active:
            waits = [m for r in rules if (m := minutes_until_start(r, now)) is not None]
            soon = [m for m in waits if m <= lookahead]
            remaining = (max_sec - (time.monotonic() - started)) / 60
            if not soon or min(soon) >= remaining:
                print(f"{now:%H:%M} 近くに対象の時間帯がないので終了")
                break
            print(f"{now:%H:%M} {min(soon)}分後に始まる時間帯を待機中")
            time.sleep(min(60, max(5, min(soon) * 60 - now.second)))
            continue

        due = []
        for r in active:
            interval = max(1, int(r.get("interval", 5))) * 60
            lc = last_check.get(r["id"])
            if lc is None or time.monotonic() - lc >= interval - 5:
                due.append(r)

        cache = {}
        for r in due:
            sid = STATIONS[r["station"]]
            try:
                if sid not in cache:
                    cache[sid] = (fetch_json(sid, "core"), fetch_json(sid, "now"))
                core, nowd = cache[sid]
                fails = 0
            except Exception as e:
                fails += 1
                print(f"{now:%H:%M} 取得失敗({fails}回目):", e, file=sys.stderr)
                if fails >= FAIL_ALERT_AFTER and not state.get("fetch_error_notified"):
                    push_line(
                        "⚠️ JR運行情報を取得できない状態が続いています。\n"
                        f"手動で確認してください。\n{PAGE.format(sid)}"
                    )
                    state["fetch_error_notified"] = True
                    save_state(state)
                last_check[r["id"]] = time.monotonic()
                continue

            last_check[r["id"]] = time.monotonic()
            probs = find_problems(r, core, nowd, now, settings)
            sent = state["sent"].setdefault(r["id"], {})
            new = [p for p in probs if is_new(p, sent.get(p["id"]))]
            print(f"{now:%H:%M} {rule_label(r)} 異常{len(probs)}件 新規{len(new)}件")
            if new:
                push_line(format_problems(r, new, nowd.get("time", "")))
                for p in new:
                    sent[p["id"]] = {"kind": p["kind"], "chien": p["chien"]}
                save_state(state)

        # 次に確認する時刻まで待つ（最大60秒ごとに設定を見直す）
        waits = []
        for r in active:
            interval = max(1, int(r.get("interval", 5))) * 60
            waits.append(last_check.get(r["id"], 0) + interval - time.monotonic())
        remaining = max_sec - (time.monotonic() - started)
        if remaining <= 0:
            break
        time.sleep(max(1, min(60, max(5, min(waits)), remaining)))

    # 最長時間で終わったのに、まだ時間帯の途中（またはすぐ次が始まる）なら、
    # 次の回を起動するようワークフローに伝える（確認を途切れさせないため）
    if time.monotonic() - started >= max_sec - 120 and settings:
        now = now_jst()
        rules = [r for r in settings.get("rules", []) if r.get("station") in STATIONS]
        need = any(rule_active(r, now) for r in rules) or any(
            (m := minutes_until_start(r, now)) is not None and m <= lookahead for r in rules
        )
        if need:
            print(f"{now:%H:%M} 時間帯が続くため次の回を起動します")
            out = os.environ.get("GITHUB_OUTPUT")
            if out:
                with open(out, "a") as f:
                    f.write("chain=1\n")


def main():
    if os.environ.get("MODE", "loop") == "once":
        run_once()
    else:
        run_loop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
