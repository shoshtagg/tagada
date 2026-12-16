"""One official duel at a time. Stop on any uncertainty or change of level."""

import argparse
import json
import os
import secrets
import time

from src.common import LeekWarsAPI, load_credentials
from src.tools.ultimate import ROOT
from src.tools.ultimate_history import measures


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
            or profile["capital"]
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
        row = dict(won=won, winner=fight["winner"], seed=fight["seed"], stats=stats)
        (root / f"{fid}.json").write_text(json.dumps(row))
        pending.unlink()
        print(row, flush=True)
        if not won or stats["errors"]:
            return


if __name__ == "__main__":
    main()
