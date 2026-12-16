"""Yahoo test: can GitHub read the league? READ-ONLY, saves nothing, never prints the keys."""
import datetime
import json
import os
import sys
from urllib import error, parse, request
from zoneinfo import ZoneInfo

LEAGUE = "478.l.86465"
BASE = "https://fantasysports.yahooapis.com/fantasy/v2/"
NAMES = ["YAHOO_CLIENT_ID", "YAHOO_CLIENT_SECRET", "YAHOO_REFRESH_TOKEN"]


def stop(msg):
    print("\nTEST FAILED: " + msg)
    sys.exit(1)


def items(d, key):
    """Yahoo's {'0': {key: ..}, '1': .., 'count': n} -> list."""
    nums = sorted((k for k in d if k.isdigit()), key=int)
    return [d[k][key] for k in nums if key in d[k]]


def merge(x):
    if isinstance(x, dict):
        return dict(x)
    out = {}
    for part in x or []:
        out.update(merge(part))
    return out


def sign_in(keys):
    body = parse.urlencode({"grant_type": "refresh_token", "client_id": keys[0], "client_secret": keys[1],
                            "redirect_uri": "oob", "refresh_token": keys[2]}).encode()
    req = request.Request("https://api.login.yahoo.com/oauth2/get_token", data=body,
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except error.HTTPError as e:
        stop(f"Yahoo refused the sign-in (HTTP {e.code}). A key was probably pasted wrong, "
             "or Yahoo doesn't accept GitHub's servers.")
    except OSError as e:
        stop(f"GitHub couldn't reach Yahoo's sign-in ({type(e).__name__}).")


def get(token, path):
    req = request.Request(BASE + path + "?format=json", headers={"Authorization": "Bearer " + token})
    try:
        with request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())["fantasy_content"]
    except error.HTTPError as e:
        stop(f"signed in, but Yahoo refused to send the league (HTTP {e.code}).")
    except OSError as e:
        stop(f"signed in, but GitHub couldn't reach the league data ({type(e).__name__}).")


def main():
    keys = [os.environ.get(n, "").strip() for n in NAMES]
    missing = [n for n, v in zip(NAMES, keys) if not v]
    if missing:
        stop("these secrets are missing or misspelled: " + ", ".join(missing))

    signed = sign_in(keys)
    token = signed["access_token"]
    print("1. Signed in to Yahoo: OK")
    new = signed.get("refresh_token")
    print("   Sign-in key:", "unchanged (good)" if new in (None, keys[2]) else "CHANGED - tell Claude")

    board = get(token, f"league/{LEAGUE}/scoreboard")["league"][1]["scoreboard"]
    pairs = []
    for m in items(board["0"]["matchups"], "matchup"):
        pairs.append([merge(t[0]) for t in items(m["0"]["teams"], "team")])
    print(f"2. This week's matchups: {len(pairs)}")
    for a, b in pairs:
        print(f"   {a['name']}  vs  {b['name']}")

    today = datetime.datetime.now(ZoneInfo("America/Toronto")).date().isoformat()
    mine = next((p for p in pairs if any(str(t["team_id"]) == "9" for t in p)), pairs[0])
    print(f"3. Lineups for {today}")
    for t in mine:
        roster = get(token, f"team/{LEAGUE}.t.{t['team_id']}/roster;date={today}")["team"][1]["roster"]
        n = len(items(roster["0"]["players"], "player"))
        print(f"   {t['name']}: {n} players")
        if not n:
            stop("the lineup came back empty.")
    if len(pairs) != 6:
        stop("expected 6 matchups.")
    print("\nTEST PASSED - tell Claude it worked.")


if __name__ == "__main__":
    main()
