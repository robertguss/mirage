"""Count document payloads. No model calls or assumptions about reader accuracy."""
import argparse
import csv
import re
import sys
from packets import packet


def references(text):
    return set(re.findall(r"[a-z0-9-]+\.md\b", text))


def walk(files, start):
    """Follow pickup routes beginning with no memory of an earlier release."""
    seen, pending = set(), {start}
    while pending:
        name = pending.pop()
        seen.add(name)
        for line in files[name].splitlines():
            if not line.startswith("- equipment log"):
                pending.update(references(line) - seen)
    return seen


def measure(variant, count, size):
    files = packet(variant, 1, count) | packet(variant, 2, count)
    entries = {"01.md", "02.md"}
    pickup = walk(files, "02.md") if variant == "C" else entries
    if files.keys() - pickup != {f for f in files if f.startswith("equipment-")}:
        raise ValueError("pickup route missed a file or reached an equipment log")

    def cost(names):
        return sum(size(files[f]) for f in names)
    return [variant, count * 2, cost(entries), cost(pickup), cost(files), len(pickup)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokens", action="store_true", help="requires optional tiktoken")
    args = parser.parse_args()
    if args.tokens:
        import tiktoken
        codec = tiktoken.get_encoding("o200k_base")
        def size(text):
            return len(codec.encode(text))
    else:
        def size(text):
            return len(text.encode())
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["format", "records", "entry_only", "pickup_read", "everything", "pickup_files"])
    for count in (0, 120, 1200):
        for variant in "ABC":
            out.writerow(measure(variant, count, size))
