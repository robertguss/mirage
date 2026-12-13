"""Materialize only the current café handoff, outside the checkout."""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def history(stage, count):
    """Deterministic background, shared byte for byte across treatments."""
    topics = ("grinder", "water filter", "fridge", "dishwasher", "milk cooler")
    records = []
    for i in range((stage - 1) * count, stage * count):
        item = topics[i % len(topics)]
        detail = (
            "Inspection complete. Next visit in 30 days.",
            "Spare part delivered. Shelf label updated.",
            "Service delayed until Friday. Technician notified.",
            "Repair approved. Invoice sent to accounting.",
            "Cleaning cycle logged. Supplies replenished.",
            "Maintenance quote expired. Request a new estimate.",
            "Annual inspection moved to Monday. Staff informed.",
        )[i % 7]
        records.append(f"- M{i+1:04} · {item} · {detail}\n")
    return "## Equipment log\n\n" + "".join(records) if records else ""


def split(text, heading):
    head, sep, tail = text.partition("## " + heading + "\n")
    if not sep:
        raise ValueError(f"missing section {heading}")
    return head.rstrip() + "\n", sep + tail


def packet(variant, stage, count=0):
    """Return the files added in one release. count is records per release."""
    name = f"{stage:02}.md"
    if stage == 3:
        return {name: (ROOT / "evaluator/reveal.md").read_text()}
    source = "narrative" if variant == "A" else "linked"
    text = (ROOT / source / name).read_text()
    log = history(stage, count)
    if variant != "C":
        if log:
            # Leave the task at the end. Use the same location in both formats.
            marker = "Answer the owner" if stage == 1 else "## Your forecast"
            i = text.index(marker)
            text = text[:i] + log + "\n" + text[i:]
        return {name: text}

    # C reuses B's words. Only file boundaries and local link paths change.
    files = {}
    archive = f"equipment-{stage}.md"
    if log:
        files[archive] = log
    if stage == 1:
        body, question = text.rsplit("\n\n", 1)
        intro, body = split(body, "Views")
        files["views.md"], body = split(body, "O1")
        files["ordinary.md"], rules = split(body, "Possible explanations")
        files["rules.md"] = rules.replace("](#o", "](ordinary.md#o") + "\n"
        routes = [
            "audiences and setup → views.md",
            "candidate rules → rules.md → ordinary.md (O1, O2)",
        ]
    else:
        intro, body = split(text, "One drink")
        singles, body = split(body, "Two drinks")
        files["single.md"] = singles.replace("01.md#o2", "ordinary.md#o2")
        files["pair.md"], question = split(body, "Your forecast")
        routes = [
            "proposal → 01.md#p1",
            "one drink → single.md (O3, O4) → ordinary.md#o2",
            "two drinks → pair.md (O5, O6)",
        ]
    if log:
        routes.append(f"equipment log → {archive}")
    index = "## Pickup map\n\n" + "".join(f"- {line}\n" for line in routes)
    return {name: intro + "\n" + index + "\n" + question, **files}


def release(dest, variant, stage, count):
    if dest.resolve().is_relative_to(ROOT.parents[1]):
        raise ValueError("use a new directory outside the checkout")
    if stage == 1:
        dest.mkdir(parents=True, exist_ok=False)
    expected = {}
    for earlier in range(1, stage):
        expected.update(packet(variant, earlier, count))
    if set(dest.iterdir()) != {dest / name for name in expected} or any(
        (dest / name).read_bytes() != text.encode() for name, text in expected.items()
    ):
        raise ValueError("reader directory differs from the previous releases")
    for name, text in packet(variant, stage, count).items():
        with (dest / name).open("x") as stream:
            stream.write(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices="ABC")
    parser.add_argument("stage", type=int, choices=(1, 2, 3))
    parser.add_argument("dest", type=Path, nargs="?")
    parser.add_argument("--history", type=int, default=0, help="equipment entries per release")
    args = parser.parse_args()
    if args.history < 0:
        parser.error("history must be nonnegative")
    if args.dest:
        release(args.dest, args.variant, args.stage, args.history)
    else:
        print(packet(args.variant, args.stage, args.history)[f"{args.stage:02}.md"], end="")
