"""Single reader transport for the café pilot. Use a private temporary directory per run."""
import argparse
import json
from pathlib import Path
import sys
import time

from packets import packet


def material(variant, count, stage, omit_route, focused=False):
    files = {}
    for i in range(1, stage + 1):
        files.update(packet(variant, i, count))
    if focused:
        for name in ("01.md", "02.md"):
            if name in files:
                files[name] = "".join(line for line in files[name].splitlines(keepends=True)
                                      if not line.startswith("- equipment log"))
    if omit_route and stage >= 2:
        files["02.md"] = "".join(line for line in files["02.md"].splitlines(keepends=True)
                                if "pair.md" not in line)
    return files


def initialize(root, variant, count, cold=False, omit_route=False, focused=False):
    root.mkdir(parents=True, exist_ok=False)
    settings = dict(variant=variant, count=count, cold=cold, omit_route=omit_route)
    if focused:
        settings["focused"] = True
    (root / "settings.json").write_text(json.dumps(settings))


def interact(root, action, names, answer=""):
    settings = json.loads((root / "settings.json").read_text())
    cold = settings.pop("cold")
    stage = 2 if cold else 1
    while (root / f"{stage}.md").exists():
        stage += 1
    if stage > 3:
        raise ValueError("session is complete")
    event = dict(time=time.time(), stage=stage, action=action)
    if action == "answer":
        if not answer.strip() or names:
            raise ValueError("submit a nonempty answer on stdin")
        with (root / f"{stage}.md").open("x") as f:
            f.write(answer)
        stage += 1
    files = material(**settings, stage=stage) if stage <= 3 else {}
    event["available"] = sorted(files)
    if action == "list":
        output = "\n".join(sorted(files))
    elif stage > 3:
        output = "Complete."
    else:
        if action == "start":
            names = ["02.md"] if cold else ["01.md"]
            if cold and settings["variant"] != "C":
                names = ["01.md", "02.md"]
        elif action == "answer":
            names = [f"{stage:02}.md"]
        event["read"] = names
        output = "\n".join(f"--- {n} ---\n{files.get(n, 'Unavailable.')}" for n in names)
    with (root / "events.jsonl").open("a") as f:
        print(json.dumps(event), file=f)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "list", "read", "answer"])
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    print(interact(Path.cwd(), args.action, args.names,
                   sys.stdin.read() if args.action == "answer" else ""))
