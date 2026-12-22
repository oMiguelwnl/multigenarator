"""Prepare blinded German Highlight comparisons and score independent reviews offline."""
import argparse
import csv
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import mean

from multilang.domain.highlights import highlight_target_pattern
from multilang.services.provider_text_adapters import _sentence_prompt
from multilang.services.text_generation import SentenceGenerationRequest
from multilang.settings import Settings

SIDES = ("anterior", "atual")
FIELDS = ("forma", "classe", "sentido", "gramatica", "naturalidade", "definicao")


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def write(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def identity(row, side):
    values = (row["palavra"], row["definicao"], row["exemplo_" + side])
    return sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()[:20]


def blind(rows, rng):
    items = {}
    for row in rows:
        for side in SIDES:
            key = identity(row, side)
            items[key] = dict(id=key, palavra=row["palavra"], definicao_alvo=row["definicao"],
                              exemplo=row["exemplo_" + side], **dict.fromkeys(FIELDS, ""))
    shuffled = list(items.values())
    rng.shuffle(shuffled)
    return shuffled


def reserve(rows, records, rng):
    index = {r["display_form"]: r for r in records if r.get("display_form")}
    baseline = [index[row["palavra"]] for row in rows]
    excluded = {r["lemma"].casefold() for r in baseline}
    excluded.update(r["display_form"].casefold() for r in baseline)
    pool = [r for r in index.values() if r.get("definitions") and r.get("ipa")
            and r.get("lemma") and r.get("part_of_speech") and r.get("definition_language") == "de"]
    rng.shuffle(pool)
    result = []
    for item in baseline:
        def distance(r):
            return (item["part_of_speech"] != r["part_of_speech"],
                    (item["display_form"] == item["lemma"]) != (r["display_form"] == r["lemma"]),
                    abs(len(item["display_form"]) - len(r["display_form"])))
        valid = [r for r in pool if r["lemma"].casefold() not in excluded
                 and r["display_form"].casefold() not in excluded]
        if not valid:
            raise ValueError("Insufficient distinct lexical entries")
        choice = min(valid, key=distance)
        excluded.update([choice["lemma"].casefold(), choice["display_form"].casefold()])
        result.append(dict(palavra=choice["display_form"], lema=choice["lemma"],
                           classe=choice["part_of_speech"], definicao=choice["definitions"][0],
                           ipa=choice["ipa"], revisada=""))
    rng.shuffle(result)
    return result


def prepare(rows, lexicon, out):
    if len(rows) != 100 or len({r["palavra"] for r in rows}) != 100:
        raise ValueError("Expected 100 distinct pilot forms")
    rng = Random(292)
    controls = [r for r in rows if r["status_atual"] == "accepted"]
    pending = [r for r in rows if r["status_atual"] == "review_required"]
    if len(pending) != 23 or len(controls) != 77:
        raise ValueError("Unexpected benchmark population")
    # Match the broad grammatical composition of the rejected items before random fill.
    def pos(row):
        return row["definicao"].partition(":")[0].strip()
    strata = Counter(map(pos, pending))
    selected = []
    for group, count in strata.most_common():
        available = [r for r in controls if pos(r) == group]
        quota = min(len(available), round(count * 17 / len(pending)), 17 - len(selected))
        selected.extend(rng.sample(available, quota))
    selected.extend(rng.sample([r for r in controls if r not in selected], 17 - len(selected)))
    sample = pending + selected
    rng.shuffle(sample)
    # Preserve the original holdout independently of subsequent changes to triage.
    holdout_rng = Random(292)
    holdout_rng.sample(controls, 17)
    holdout_rng.shuffle(list(range(40)))
    held = reserve(rows, lexicon.values(), holdout_rng)
    forms = Counter()
    lengths = Counter()
    variants = {v: Settings(_env_file=None, highlight_de_prompt=v)
                for v in ("current", "previous", "compact")}
    for row in rows:
        target = highlight_target_pattern(row["palavra"])
        for side in SIDES:
            if len(target.findall(row["exemplo_" + side])) != 1:
                forms[side] += 1
        request = SentenceGenerationRequest(display_form=row["palavra"], lemma=row["palavra"],
            definitions_html=row["definicao"], target_language="de", translation_target_language="de",
            source_type="kindle-highlights", require_study_form=True)
        for name, settings in variants.items():
            lengths[name] += len(_sentence_prompt(request, settings))
    review = blind(rows, rng)
    out.mkdir(exist_ok=True, parents=True)
    write(out / "revisao-cega.csv", review)
    write(out / "reserva.csv", held)
    lemmas = {r["display_form"]: r["lemma"] for r in lexicon.values() if r.get("display_form")}
    def inputs(items):
        return [dict(palavra=r["palavra"], lema=lemmas[r["palavra"]], definicao=r["definicao"]) for r in items]
    write(out / "triagem.csv", inputs(sample))
    write(out / "piloto.csv", inputs(rows))
    summary = dict(unique_examples=len(review), form_failures=forms,
                   user_prompt_characters=lengths, reserve_reviewed=False,
                   hashes={p.name: sha256(p.read_bytes()).hexdigest() for p in out.glob("*.csv")})
    (out / "offline.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    return summary


def pair_runs(paths, out):
    paired = []
    if not paths or len(paths) % 2:
        raise ValueError("Expected control and candidate pairs")
    for left, right in zip(paths[::2], paths[1::2], strict=True):
        def load(path):
            return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
        baseline, candidate = load(left), load(right)
        if len(baseline) not in (40, 100) or len({r["palavra"] for r in baseline}) != len(baseline):
            raise ValueError("Incomplete or duplicated control")
        for a, b in zip(baseline, candidate, strict=True):
            if (a["palavra"], a["definicao"]) != (b["palavra"], b["definicao"]):
                raise ValueError("Mismatched item or meaning")
            paired.append(dict(palavra=a["palavra"], definicao=a["definicao"],
                               exemplo_anterior=a["exemplo"], exemplo_atual=b["exemplo"],
                               status_anterior=a["status"], status_atual=b["status"],
                               custo_anterior=a["cost"], custo_atual=b["cost"]))
    out.mkdir(parents=True, exist_ok=False)
    write(out / "comparacao.csv", paired)
    write(out / "revisao-cega.csv", blind(paired, Random(292)))
    return [sum(float(r["custo_" + side]) for r in paired) for side in SIDES]


def score(rows, reviews, costs):
    if len(costs) != 2 or not all(0 < c < float("inf") for c in costs):
        raise ValueError("Two known positive costs required")
    labels = {}
    for row in reviews:
        if any(row[k] not in {"0", "1"} for k in FIELDS) or row["id"] in labels:
            raise ValueError("Each review needs six binary judgments and a unique ID")
        key = identity(dict(palavra=row["palavra"], definicao=row["definicao_alvo"],
                            exemplo_check=row["exemplo"]), "check")
        if key != row["id"]:
            raise ValueError("Review example modified")
        labels[key] = all(row[k] == "1" for k in FIELDS)
    if set(labels) != {identity(r, side) for r in rows for side in SIDES}:
        raise ValueError("Incomplete or unrelated review")
    results = {}
    paired = {}
    for side, cost in zip(SIDES, costs, strict=True):
        good = [labels[identity(r, side)] for r in rows]
        if any(r["status_" + side] not in {"accepted", "review_required"} for r in rows):
            raise ValueError("Unknown status")
        accepted = [r["status_" + side] == "accepted" for r in rows]
        delivered = [int(g and a) for g, a in zip(good, accepted, strict=True)]
        n = sum(delivered)
        results[side] = dict(correct=n, false_accepts=sum(accepted)-n, false_rejections=sum(good)-n,
                             usd_per_correct=cost/n if n else None)
        for r, value in zip(rows, delivered, strict=True):
            paired.setdefault(r["palavra"], {s: [] for s in SIDES})[side].append(value)
    deltas = [mean(v["atual"]) - mean(v["anterior"]) for v in paired.values()]
    rng = Random(292)
    draws = sorted(mean(rng.choices(deltas, k=len(deltas))) for _ in range(5000))
    results["paired_difference_95_pp"] = [100*draws[124], 100*draws[4874]]
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("comparison", type=Path)
    prep.add_argument("index", type=Path)
    prep.add_argument("out", type=Path)
    audit = commands.add_parser("score")
    audit.add_argument("comparison", type=Path)
    audit.add_argument("reviews", type=Path)
    audit.add_argument("--costs", type=float, nargs=2, required=True)
    pair = commands.add_parser("pair")
    pair.add_argument("out", type=Path)
    pair.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()
    if args.action == "pair":
        print(pair_runs(args.runs, args.out))
    elif args.action == "prepare":
        print(prepare(read(args.comparison), json.loads(args.index.read_text(encoding="utf-8-sig")), args.out))
    else:
        print(json.dumps(score(read(args.comparison), read(args.reviews), args.costs), indent=2))
