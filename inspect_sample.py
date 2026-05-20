"""
Dump the contents of every saved API sample to the terminal.

Usage:
    python inspect_sample.py                    # show all (compact)
    python inspect_sample.py --full             # show all (no truncation)
    python inspect_sample.py VISA               # one sample, compact
    python inspect_sample.py FLIGHTS --full     # one sample, full
    python inspect_sample.py FLIGHTS --raw      # raw saved JSON, NO truncation, NO unwrapping
    python inspect_sample.py FLIGHTS --keys     # only show structure (key paths)
"""
import json
import sys
from pathlib import Path

SAMPLES_DIR = Path(__file__).parent / "data" / "samples"


def truncate(obj, max_list=2, max_str=200, depth=0, max_depth=6):
    if depth > max_depth:
        return "...(deep)..."
    if isinstance(obj, dict):
        return {k: truncate(v, max_list, max_str, depth + 1, max_depth) for k, v in obj.items()}
    if isinstance(obj, list):
        if len(obj) > max_list:
            head = [truncate(x, max_list, max_str, depth + 1, max_depth) for x in obj[:max_list]]
            return head + [f"...({len(obj) - max_list} more items)..."]
        return [truncate(x, max_list, max_str, depth + 1, max_depth) for x in obj]
    if isinstance(obj, str) and len(obj) > max_str:
        return obj[:max_str] + f"...({len(obj) - max_str} more chars)..."
    return obj


def walk_keys(obj, prefix="", max_depth=6, depth=0, lines=None):
    """Print the structural skeleton of an object — key paths only."""
    if lines is None:
        lines = []
    if depth > max_depth:
        lines.append(f"{prefix} ...(deep)...")
        return lines
    if isinstance(obj, dict):
        for k, v in obj.items():
            new_prefix = f"{prefix}.{k}" if prefix else k
            if isinstance(v, (dict, list)) and v:
                if isinstance(v, list):
                    lines.append(f"{new_prefix}[]  ({len(v)} items)")
                    if v and isinstance(v[0], (dict, list)):
                        walk_keys(v[0], new_prefix + "[0]", max_depth, depth + 1, lines)
                else:
                    lines.append(f"{new_prefix}  (dict)")
                    walk_keys(v, new_prefix, max_depth, depth + 1, lines)
            else:
                type_name = type(v).__name__
                preview = repr(v)[:60] if v is not None else "null"
                lines.append(f"{new_prefix} = <{type_name}> {preview}")
    elif isinstance(obj, list):
        if obj and isinstance(obj[0], (dict, list)):
            walk_keys(obj[0], prefix + "[0]", max_depth, depth + 1, lines)
    return lines


def dump(name: str, path: Path, mode: str):
    print(f"\n{'━' * 70}")
    print(f"  {name}   ({mode})")
    print(f"{'━' * 70}")
    try:
        with open(path) as f:
            data = json.load(f)
    except Exception as e:
        print(f"  Could not read: {e}")
        return

    if mode == "raw":
        # Print the saved file verbatim, no truncation, no unwrapping
        print(json.dumps(data, indent=2, default=str))
        return

    if mode == "keys":
        if isinstance(data, dict):
            print(f"  Top-level keys: {list(data.keys())}\n")
        lines = walk_keys(data)
        for line in lines:
            print(f"  {line}")
        return

    # Default + full modes: unwrap error envelopes for readability
    if isinstance(data, dict):
        print(f"\n  Top-level keys: {list(data.keys())}\n")

    api_payload = data
    if isinstance(data, dict) and "details" in data and isinstance(data["details"], dict):
        api_payload = data["details"].get("body") or data["details"]
        print(">>> ERROR result. message:")
        print(f"    {data.get('message')}")
        print(f">>> details.status_code: {data['details'].get('status_code')}")
        print(">>> Showing details.body:\n")

    if mode == "full":
        print(json.dumps(api_payload, indent=2, default=str))
    else:
        print(json.dumps(truncate(api_payload), indent=2, default=str))


def main():
    args = sys.argv[1:]
    flags = {a for a in args if a.startswith("--")}
    targets = [a for a in args if not a.startswith("--")]

    if "--raw" in flags:
        mode = "raw"
    elif "--keys" in flags:
        mode = "keys"
    elif "--full" in flags:
        mode = "full"
    else:
        mode = "compact"

    if not SAMPLES_DIR.exists():
        print(f"No samples directory at {SAMPLES_DIR}. Run diagnose.py first.")
        return

    files = sorted(SAMPLES_DIR.glob("*.json"))
    if targets:
        wanted = [t.lower() for t in targets]
        files = [f for f in files if any(w in f.stem.lower() for w in wanted)]
        if not files:
            print(f"No samples matching: {targets}")
            return

    for f in files:
        dump(f.stem, f, mode)

    print(f"\n{'━' * 70}")
    print("Modes:")
    print("  python inspect_sample.py FLIGHTS --raw     # raw saved file, no truncation")
    print("  python inspect_sample.py FLIGHTS --keys    # structure only (key paths)")
    print("  python inspect_sample.py FLIGHTS --full    # full content, unwrapped")


if __name__ == "__main__":
    main()