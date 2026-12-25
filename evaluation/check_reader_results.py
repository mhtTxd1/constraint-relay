"""Rebuild the 110 development and fresh reader inputs, then audit archived scores."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from handoff_trials import ARMS, prepare


def verify(name, encoder):
    path = HERE / "results" / ("reader-" + ("retest" if name == "first" else name) + "-0.7.json")
    target = json.loads(path.read_bytes())
    totals, review = defaultdict(Counter), defaultdict(Counter)
    rows = defaultdict(dict)
    changes = []
    n = 0
    for matched in (False, True):
        recorded = target["matched"] if matched else target
        rebuilt = prepare(900, dataset=name, matched=matched, encoder=encoder)
        for key in ("dataset_sha256", "base_budget"):
            if recorded[key] != rebuilt[key]:
                raise ValueError(f"{name}: wrong {key}")
        if recorded["packets"].keys() != rebuilt["packets"].keys():
            raise ValueError(f"{name}: missing batch")
        for batch, packets in rebuilt["packets"].items():
            for now, old in zip(packets, recorded["packets"][batch], strict=True):
                trial, arm = old["trial"], old["arm"]
                if any(old[k] != v for k, v in now.items()) or arm in rows[trial]:
                    raise ValueError(f"{name}: packet mismatch at {trial}/{arm}")
                rows[trial][arm] = old
                n += 1
                bits = old["score"]
                if not old["answer"].strip() or bits not in ("00", "10", "01", "11"):
                    raise ValueError(f"{name}: invalid response at {trial}/{arm}")
                cost = old["handoff_bytes"] + old["followup_bytes"]
                totals[arm].update(facts=bits.count("1"), both=int(bits == "11"),
                                   answered=int(bits != "00"), bytes=cost, tokens=old["tokens"],
                                   handoff_bytes=old["handoff_bytes"], followup_bytes=old["followup_bytes"],
                                   followups=int(old["followup_bytes"] > 0))
                if "review" in target:
                    checked = target["review"]["scores"][trial][arm]
                    if checked not in ("00", "10", "01", "11"):
                        raise ValueError(f"{name}: invalid second score")
                    review[arm].update(facts=checked.count("1"), both=int(checked == "11"))
                    if bits != checked:
                        changes.append([trial, arm, bits, checked])
    for trial, variants in rows.items():
        if variants.keys() != set(ARMS) | {"offline_matched"}:
            raise ValueError(f"{name}: missing variant in {trial}")
        delta = sum(variants["host"][k] - variants["offline"][k]
                    for k in ("handoff_bytes", "followup_bytes"))
        if not 0 <= delta <= 512:
            raise ValueError(f"{name}: excess cost in {trial}")
    matched = round((totals["host"]["bytes"] - totals["offline"]["bytes"]) / len(rows))
    if target["matched"]["base_budget"] != 900 + matched or totals != target["totals"]:
        raise ValueError(f"{name}: incorrect budget or totals")
    if review and (review != target["review"]["totals"] or sorted(changes) != target["review"]["changed"]):
        raise ValueError(f"{name}: incorrect adjudication")
    print(f"{name}: verified {n} packets and score totals", flush=True)


if __name__ == "__main__":
    enc = None
    if sys.argv[1:] == ["--tokens"]:
        from assist_cost import tokenizer
        enc, _ = tokenizer("local")
    elif sys.argv[1:]:
        raise SystemExit("Use --tokens for local token verification or omit it")
    for dataset in ("first", "check"):
        verify(dataset, enc)
