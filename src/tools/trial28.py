"""Level 97, identical budgets and gear; log only our own operation counter."""
import json
import re
from src.tools.guard28 import guarded
from src.tools.ultimate import (ROOT, PANEL, GeneratorPool, DEFAULT_JVM_FLAGS, artifact,
                                scenario, result, collect_logs, ensure_batch_main)


def main():
    me, *foes = json.loads(PANEL.read_text())
    me.update(level=97, life=924, strength=328, weapons=[40, 60],
              chips=[4, 8, 11, 22, 30, 32, 73, 96])
    foes.extend(json.loads((ROOT / "tests/ultimate/unseen.json").read_text()))
    rivals = [p for p in foes if p["resistance"] >= 100 and p["strength"] >= 200]
    rivals += json.loads((ROOT / "tests/ultimate/poison.json").read_text())[:4]
    ensure_batch_main()
    flags = (*DEFAULT_JVM_FLAGS[:-1], "-Xmx384m")
    with GeneratorPool(workers=2, jvm_flags=flags) as pool:
        for mode in ("pierce", "select"):
            path = artifact(guarded(mode))
            jobs = [json.dumps(scenario(me, foe, path, 970028)) for foe in rivals]
            for i, raw in enumerate(pool.map(jobs)):
                row = result(raw)
                peaks = [int(a) / int(b) for entity, _, msg in collect_logs(raw)
                         if entity == 0 for a,b in re.findall(r"ops (\d+)/(\d+)", msg)]
                if not peaks or max(peaks) >= .28 or row.get("errors") or row.get("warnings"):
                    raise RuntimeError(i, row, peaks)
                print(mode, i, row["outcome"], max(peaks), flush=True)


if __name__ == "__main__":
    main()
