"""Reads all 12 lineups for tonight from Yahoo and writes lineups.json for the phone page.

READ-ONLY (HTTP GET only). The keys come from GitHub secrets and are never printed or saved.
Only team names, the first names below, player names, slots, injury tags and week totals are written.
"""
import datetime
import json
import os
import sys
import time
from urllib import error, parse, request
from zoneinfo import ZoneInfo

LEAGUE = "478.l.86465"
BASE = "https://fantasysports.yahooapis.com/fantasy/v2/"
NAMES = ["YAHOO_CLIENT_ID", "YAHOO_CLIENT_SECRET", "YAHOO_REFRESH_TOKEN"]
MANAGERS = {1: "Skim", 2: "inho", 3: "tony", 4: "Cpark", 5: "Chris", 6: "Charlie", 7: "Ogs",
            8: "Jonathan", 9: "Prime", 10: "Sam", 11: "karam", 12: "HK"}
BENCH = {"BN", "IL", "IL+", "NA", ""}
CATS = ["FGM", "FGA", "FTM", "FTA", "3PT", "PTS", "REB", "AST", "ST", "BLK", "TO"]
PAIR = {"9004003": ("FGM", "FGA"), "9007006": ("FTM", "FTA")}
ONE = {"10": "3PT", "12": "PTS", "15": "REB", "16": "AST", "17": "ST", "18": "BLK", "19": "TO"}


def stop(msg):
    print("\nFAILED: " + msg)
    sys.exit(1)


def items(d, key):
    """Yahoo's {'0': {key: ..}, '1': .., 'count': n} -> list (an empty collection can be a list)."""
    if not isinstance(d, dict):
        return []
    return [d[k][key] for k in sorted((k for k in d if k.isdigit()), key=int) if key in d[k]]


def merge(x):
    if isinstance(x, dict):
        return dict(x)
    out = {}
    for part in x or []:
        out.update(merge(part))
    return out


def num(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def stats_of(stats):
    out = dict.fromkeys(CATS, 0)
    for s in stats or []:
        sid, val = str(s["stat"]["stat_id"]), str(s["stat"]["value"])
        if sid in PAIR:
            made, _, att = val.partition("/")
            out[PAIR[sid][0]], out[PAIR[sid][1]] = num(made), num(att)
        elif sid in ONE:
            out[ONE[sid]] = num(val)
    return out


class Yahoo:
    def __init__(self, keys):
        body = parse.urlencode({"grant_type": "refresh_token", "client_id": keys[0], "client_secret": keys[1],
                                "redirect_uri": "oob", "refresh_token": keys[2]}).encode()
        req = request.Request("https://api.login.yahoo.com/oauth2/get_token", data=body,
                              headers={"Content-Type": "application/x-www-form-urlencoded"})
        self.token = self.read(req, "the sign-in")["access_token"]

    @staticmethod
    def read(req, what):
        last = ""
        for i in range(3):
            try:
                with request.urlopen(req, timeout=30) as r:
                    return json.loads(r.read())
            except error.HTTPError as e:
                last = f"HTTP {e.code}"
                if e.code in (400, 401, 403, 404):
                    break
            except (OSError, ValueError) as e:
                last = type(e).__name__
            time.sleep(3 * (i + 1))
        stop(f"Yahoo didn't send {what} ({last}).")

    def get(self, path):
        req = request.Request(BASE + path + "?format=json", headers={"Authorization": "Bearer " + self.token})
        return self.read(req, path)["fantasy_content"]


def board(y, date):
    """This week's matchups. Yahoo's 'current week' can lag around Sunday night, so check the dates."""
    data = y.get(f"league/{LEAGUE}/scoreboard")
    for _ in range(2):
        sb = data["league"][1]["scoreboard"]
        ms = items(sb["0"]["matchups"], "matchup")
        if not ms:
            stop("no matchups this week.")
        wk = int(ms[0]["week"])
        step = 1 if date > ms[0]["week_end"] else -1 if date < ms[0]["week_start"] else 0
        if not step:
            break
        data = y.get(f"league/{LEAGUE}/scoreboard;week={wk + step}")
    return wk, ms


def build(y, date, prev):
    wk, ms = board(y, date)
    pairs, teams, week_now, today = [], {}, {}, {}
    for m in ms:
        pair = []
        for t in items(m["0"]["teams"], "team"):
            info = merge(t[0])
            n = int(info["team_id"])
            pair.append(n)
            week_now[n] = stats_of(((t[1] if len(t) > 1 else {}).get("team_stats") or {}).get("stats"))
            teams[n] = {"name": info["name"], "mgr": MANAGERS.get(n, ""), "players": []}
        pairs.append(pair)
    for n, team in teams.items():
        data = y.get(f"team/{LEAGUE}.t.{n}/roster;date={date}/players/stats;type=date;date={date}")
        today[n] = dict.fromkeys(CATS, 0)
        for p in items(data["team"][1]["roster"]["0"]["players"], "player"):
            info, extra = merge(p[0]), {}
            for part in p[1:]:
                if isinstance(part, dict):
                    extra.update(part)
            slot = merge(extra.get("selected_position")).get("position", "")
            team["players"].append({"n": info["name"]["full"], "t": info.get("editorial_team_abbr", "").upper(),
                                    "s": slot, "inj": info.get("status") or ""})
            if slot not in BENCH:
                st = stats_of((extra.get("player_stats") or {}).get("stats"))
                for c in CATS:
                    today[n][c] += st[c]
        if not team["players"]:
            stop(f"{team['name']}'s lineup came back empty.")

    # week totals BEFORE tonight: the page adds tonight's live plays on top of these
    started = any(any(d.values()) for d in today.values())
    keep = started and prev.get("date") == date and prev.get("base") == "before games"
    for n, team in teams.items():
        old = (prev.get("teams") or {}).get(str(n), {}).get("week")
        team["week"] = old if keep and old else {c: max(0, week_now[n][c] - today[n][c]) for c in CATS}
    return {"updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "date": date, "wk": wk, "base": "before games" if keep or not started else "subtracted",
            "pairs": pairs, "teams": {str(n): t for n, t in sorted(teams.items())}}


def main():
    keys = [os.environ.get(n, "").strip() for n in NAMES]
    if not all(keys):
        stop("missing secrets: " + ", ".join(n for n, v in zip(NAMES, keys) if not v))
    try:
        with open("prev.json", encoding="utf-8") as f:
            prev = json.load(f)
    except (OSError, ValueError):
        prev = {}
    # games after midnight still belong to the night before
    date = (datetime.datetime.now(ZoneInfo("America/Toronto")) - datetime.timedelta(hours=5)).date().isoformat()
    out = build(Yahoo(keys), date, prev)
    with open("lineups.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"OK - week {out['wk']}, {date}, {len(out['pairs'])} matchups, "
          f"{sum(len(t['players']) for t in out['teams'].values())} players, week totals: {out['base']}")


if __name__ == "__main__":
    main()
