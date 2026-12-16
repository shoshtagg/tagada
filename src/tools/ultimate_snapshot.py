"""Authenticated local checkpoint. Never submit a fight or buy anything."""

import argparse
import hashlib
import json
import os
import time

from src.common import LeekWarsAPI, load_credentials
from src.tools.ultimate import PANEL, ROOT


def snapshot(profile, farmer):
    stats = {
        k: profile["total_" + k]
        for k in "life tp mp strength agility frequency wisdom resistance science magic cores ram".split()
    }
    stats["level"] = profile["level"]
    for kind in ("weapons", "chips"):
        stats[kind] = sorted(x["template"] for x in profile[kind])
    reserve = {
        k: sorted((x["template"], x.get("quantity", 1)) for x in farmer[k])
        for k in ("chips", "weapons", "components", "resources")
    }
    return dict(
        stats=stats,
        components=[x["template"] if x else None for x in profile["components"]],
        capital=profile["capital"],
        habs=farmer["habs"],
        reserve=reserve,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("leek", type=int)
    args = parser.parse_args()
    os.umask(0o077)
    api = LeekWarsAPI()
    farmer = api.login(*load_credentials())
    if str(args.leek) not in farmer["leeks"]:
        raise ValueError("not owned")
    time.sleep(1)
    profile = api.session.get(f"{api.BASE_URL}/leek/get/{args.leek}", timeout=20).json()
    if profile["farmer"]["id"] != farmer["id"]:
        raise ValueError("unexpected owner")
    data = snapshot(profile, farmer)
    time.sleep(1)
    code = api.read_ai(profile["ai"]["path"])
    if not code:
        raise ValueError("empty source")
    data["source"] = hashlib.sha256(code.encode()).hexdigest()
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    root = ROOT / ".cache" / "snapshots" / str(args.leek)
    path = root / digest
    if path.exists() and (path / "ready").exists():
        print("Already archived", digest)
        return
    path.mkdir(parents=True, exist_ok=True)
    (path / "entry.leek").write_text(code)
    (path / "state.json").write_text(json.dumps(data))
    panel = json.loads(PANEL.read_text())
    panel[0] = data["stats"]
    (path / "current.json").write_text(json.dumps(panel))
    # Reconstruct the reference only when both sides of the comparison are owned.
    if (
        22 in panel[0]["chips"]
        and 94 not in panel[0]["chips"]
        and any(k == 94 and n > 0 for k, n in data["reserve"]["chips"])
    ):
        panel[0]["chips"] = sorted(94 if x == 22 else x for x in panel[0]["chips"])
    if 94 in panel[0]["chips"] and 22 not in panel[0]["chips"]:
        (path / "reference.json").write_text(json.dumps(panel))
    (path / "ready").touch()
    print(
        "Checkpoint", path, "level", data["stats"]["level"], "capital", data["capital"]
    )


if __name__ == "__main__":
    main()
