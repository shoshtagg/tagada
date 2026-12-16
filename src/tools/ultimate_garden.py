"""One official duel at a time. Stop on any uncertainty or change of level."""

import argparse
import json
import os
import re
import secrets
import time

from src.common import LeekWarsAPI, load_credentials
from src.tools.ultimate import ROOT
from src.tools.ultimate_history import measures


def diagnostics(logs, owner):
    entries = [e for bucket in logs.get(str(owner), {}).values() for e in bucket]
    peaks = [
        int(a) / int(b)
        for e in entries
        if len(e) >= 3
        for a, b in re.findall(r"ops (\d+)/(\d+)", str(e[2]))
        if int(b) > 0
    ]
    return {
        "peak": max(peaks, default=None),
        "errors": sum(e[1] in (3, 8) for e in entries if len(e) > 1),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("leek", type=int)
    parser.add_argument("--play", action="store_true")
    parser.add_argument(
        "--reviewed", type=int, help="ID of the latest reviewed loss or draw"
    )
    args = parser.parse_args()
    os.umask(0o077)
    api = LeekWarsAPI()
    farmer = api.login(*load_credentials())
    key = str(args.leek)
    if key not in farmer["leeks"]:
        raise ValueError("not owned")

    def get(endpoint):
        time.sleep(2)
        r = api.session.get(api.BASE_URL + "/" + endpoint, timeout=20)
        r.raise_for_status()
        return r.json()

    root = ROOT / ".cache" / "garden" / key
    root.mkdir(exist_ok=True, parents=True)
    pending = root / "pending"
    source = (ROOT / "TAGADA_ULTIMATE.leek").read_text()
    initial = get("leek/get/" + key)
    history = get("history/get-leek-history/" + key)["fights"]
    last = next((x for x in history if x["type"] == 0 and x["context"] == 2), None)
    if last and last["result"] != "win" and args.reviewed != last["id"]:
        print("Review required", last["id"])
        return
    if not args.play:
        print("Dry run", initial["level"], farmer["fights"])
        return
    while True:
        time.sleep(2)
        farmer = api.refresh_farmer()
        profile = get("leek/get/" + key)
        if (
            farmer["fights"] < 1
            or profile["capital"] != initial["capital"]
            or profile["level"] != initial["level"]
        ):
            return
        if not profile["ai"]["valid"] or sorted(
            x["template"] for x in profile["chips"]
        ) != [4, 8, 11, 22, 30, 32, 73, 96]:
            return
        time.sleep(2)
        if api.read_ai(profile["ai"]["path"]) != source:
            raise ValueError("AI differs from release")
        opponents = get("garden/get-leek-opponents/" + key)["opponents"]
        if not opponents:
            return
        target = secrets.choice(opponents)
        time.sleep(2)
        # Exclusive marker prevents retries if the response to a POST was lost.
        with pending.open("x") as out:
            fid = api.start_solo_fight(args.leek, target["id"])
            print(fid, file=out)
        print("Fight", fid, flush=True)
        for _ in range(12):
            time.sleep(4)
            fight = get("fight/get/" + str(fid))
            if fight.get("status") == 2:
                break
        else:
            return
        data = fight["data"]
        stats = measures(data, farmer["id"])
        if not stats:
            return
        me = next(
            x for x in data["leeks"] if x["type"] == 0 and x["farmer"] == farmer["id"]
        )
        won = fight["winner"] == me["team"]
        # Save a local replay even if the separate diagnostics request fails.
        replay = {k: fight[k] for k in ("data", "winner", "seed")}
        (root / f"{fid}.replay.json").write_text(json.dumps(replay))
        diag = diagnostics(get("fight/get-logs/" + str(fid)), farmer["id"])
        row = dict(
            won=won,
            winner=fight["winner"],
            seed=fight["seed"],
            stats=stats,
            diagnostics=diag,
            level=profile["level"],
            enemy_level=target["level"],
        )
        (root / f"{fid}.json").write_text(json.dumps(row))
        pending.unlink()
        print(row, flush=True)
        if (
            not won
            or stats["errors"]
            or diag["errors"]
            or diag["peak"] is None
            or diag["peak"] >= 0.9
        ):
            return


if __name__ == "__main__":
    main()
