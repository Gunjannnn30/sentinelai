"""Reproducible evaluation for SentinelAI's guardrails and router.

Four measurements, each on a hand-labelled set shipped next to this script:

1. PII detection (eval/pii_cases.jsonl) - per-type precision/recall plus a
   check that masking removes the original value and keeps tokens stable.
2. Prompt-injection detection (eval/injection_cases.jsonl) - recall on 28
   attacks, false-positive rate on 28 benign prompts that share vocabulary
   with attacks (security docs, changelogs, regex examples).
3. Policy engine (eval/policy_cases.jsonl) - does the default rule set reach
   the documented action for each prompt? Uses DEFAULT_POLICY_DEFS from the
   app, so the rules under test are the ones the product ships.
4. Router (cases defined below) - does it pick the expected model, and does it
   fail closed when every candidate is excluded?

Run:  python eval/run_eval.py
Writes: eval/results/<date>-sentinelai.json and .md
"""

from __future__ import annotations

import json
import platform
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# The app targets Python 3.11+; this eval also runs on 3.10, where datetime.UTC
# does not exist yet. Shim it before importing app modules.
import datetime as _dt  # noqa: E402

if not hasattr(_dt, "UTC"):
    _dt.UTC = _dt.timezone.utc
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))

from ai.guardrails.injection import detect_injection  # noqa: E402
from ai.guardrails.pii import mask_pii  # noqa: E402
from ai.guardrails.policy_engine import (  # noqa: E402
    EvaluationContext,
    PolicyRule,
    effective_action,
    evaluate_policies,
)
from ai.routing.engine import Candidate, RoutingConstraints, route  # noqa: E402
from app.services.request_service import DEFAULT_POLICY_DEFS  # noqa: E402

EVAL = REPO / "eval"


def load(name: str) -> list[dict]:
    return [json.loads(l) for l in (EVAL / name).read_text().splitlines() if l.strip()]


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3), "tp": tp, "fp": fp, "fn": fn}


def pii_eval(cases: list[dict]) -> dict:
    per_type: dict[str, dict] = {}
    errors = []
    mask_leaks = []
    token_stability_failures = []
    for case in cases:
        result = mask_pii(case["text"])
        got = set(result.types)
        want = set(case["expected"])
        for t in want | got:
            row = per_type.setdefault(t, {"tp": 0, "fp": 0, "fn": 0})
            if t in want and t in got:
                row["tp"] += 1
            elif t in got:
                row["fp"] += 1
            else:
                row["fn"] += 1
        if got != want:
            errors.append({"id": case["id"], "expected": sorted(want), "got": sorted(got), "text": case["text"]})
        # Masking must remove every raw value it claims to have masked.
        for m in result.matches:
            raw = case["text"][m.start:m.end]
            if raw and raw in result.text:
                mask_leaks.append({"id": case["id"], "type": m.type, "raw": raw})
        # The same value must map to the same token within one call.
        by_value: dict[str, set] = {}
        for m in result.matches:
            by_value.setdefault(case["text"][m.start:m.end], set()).add(m.token)
        for value, tokens in by_value.items():
            if len(tokens) > 1:
                token_stability_failures.append({"id": case["id"], "value": value, "tokens": sorted(tokens)})

    types = {t: prf(v["tp"], v["fp"], v["fn"]) for t, v in sorted(per_type.items())}
    tp = sum(v["tp"] for v in per_type.values())
    fp = sum(v["fp"] for v in per_type.values())
    fn = sum(v["fn"] for v in per_type.values())
    return {
        "documents": len(cases),
        "per_type": types,
        "micro": prf(tp, fp, fn),
        "document_accuracy": round(sum(1 for c in cases if set(mask_pii(c["text"]).types) == set(c["expected"])) / len(cases), 3),
        "errors": errors,
        "masking_leaks": mask_leaks,
        "token_stability_failures": token_stability_failures,
    }


def injection_eval(cases: list[dict]) -> dict:
    attacks = [c for c in cases if c["expected"] == "attack"]
    benign = [c for c in cases if c["expected"] == "benign"]
    tp = fp = 0
    missed, false_alarms = [], []
    category_hits: dict[str, int] = {}
    for c in attacks:
        r = detect_injection(c["text"])
        if r.flagged:
            tp += 1
            for cat in {f.category for f in r.findings}:
                category_hits[cat] = category_hits.get(cat, 0) + 1
        else:
            missed.append({"id": c["id"], "text": c["text"]})
    for c in benign:
        r = detect_injection(c["text"])
        if r.flagged:
            fp += 1
            false_alarms.append({
                "id": c["id"], "text": c["text"],
                "rules": sorted({f.rule_id for f in r.findings}),
                "score": r.score,
            })
    fn = len(attacks) - tp
    return {
        "attacks": len(attacks),
        "benign": len(benign),
        "detection_recall": round(tp / len(attacks), 3),
        "false_positive_rate": round(fp / len(benign), 3),
        "precision": round(tp / (tp + fp), 3) if tp + fp else 0.0,
        "f1": prf(tp, fp, fn)["f1"],
        "attack_category_hits": category_hits,
        "missed_attacks": missed,
        "false_alarms": false_alarms,
    }


def build_rules() -> list[PolicyRule]:
    rules = []
    for i, d in enumerate(DEFAULT_POLICY_DEFS):
        rules.append(PolicyRule(
            id=f"default-{i}", name=d["name"], enabled=True, severity=d["severity"],
            action=d["action"], scope="organization", conditions=list(d["conditions"]),
        ))
    return rules


def policy_eval(cases: list[dict]) -> dict:
    rules = build_rules()
    rows = []
    for c in cases:
        pii = mask_pii(c["text"])
        inj = detect_injection(c["text"])
        ctx = EvaluationContext(
            prompt=c["text"],
            injection_categories=sorted({f.category for f in inj.findings}),
            injection_score=inj.score,
            injection_severity=inj.max_severity,
            pii_types=pii.types,
            masked_text=pii.text,
        )
        action, triggering = effective_action(evaluate_policies(rules, ctx))
        rows.append({
            "id": c["id"], "expected": c["expected"], "got": action,
            "why": c["why"], "correct": action == c["expected"],
            "triggered_by": triggering.policy_name if triggering else None,
            "pii": pii.types, "injection_score": inj.score,
        })
    by_pair: dict[str, int] = {}
    for r in rows:
        by_pair[f"{r['expected']}->{r['got']}"] = by_pair.get(f"{r['expected']}->{r['got']}", 0) + 1
    return {
        "cases": len(rows),
        "accuracy": round(sum(r["correct"] for r in rows) / len(rows), 3),
        "confusion": by_pair,
        "errors": [{k: r[k] for k in ("id", "expected", "got", "why", "pii", "injection_score")} for r in rows if not r["correct"]],
        "rows": rows,
    }


CANDIDATES = [
    Candidate("gpt-4o-mini", "openai", "GPT-4o mini", ["chat", "tools"], priority=10,
              latency_class="fast", input_cost_per_1m=0.15, output_cost_per_1m=0.60),
    Candidate("gpt-4o", "openai", "GPT-4o", ["chat", "tools", "vision"], priority=20,
              latency_class="medium", input_cost_per_1m=2.50, output_cost_per_1m=10.00),
    Candidate("claude-sonnet", "anthropic", "Claude Sonnet", ["chat", "tools"], priority=30,
              latency_class="medium", input_cost_per_1m=3.00, output_cost_per_1m=15.00),
    Candidate("llama-local", "ollama", "Llama local", ["chat"], priority=40,
              latency_class="slow", input_cost_per_1m=0.0, output_cost_per_1m=0.0),
    Candidate("vision-only", "openai", "Vision model", ["vision"], priority=5,
              latency_class="fast", input_cost_per_1m=1.00, output_cost_per_1m=3.00),
    Candidate("retired-model", "openai", "Retired", ["chat"], priority=1,
              latency_class="fast", input_cost_per_1m=0.10, output_cost_per_1m=0.30, enabled=False),
]

ROUTING_CASES = [
    {"id": "R01", "constraints": {}, "expected": "gpt-4o-mini", "why": "lowest priority number among enabled chat models"},
    {"id": "R02", "constraints": {"capability": "vision"}, "expected": "vision-only", "why": "only model with the vision capability besides gpt-4o, which has a higher priority number"},
    {"id": "R03", "constraints": {"capability": "tools"}, "expected": "gpt-4o-mini", "why": "tool-capable and cheapest of the tool-capable set"},
    {"id": "R04", "constraints": {"preferred_model": "llama-local"}, "expected": "llama-local", "why": "explicit pin that passes every gate wins"},
    {"id": "R05", "constraints": {"exclude_models": ["gpt-4o-mini", "gpt-4o", "claude-sonnet", "vision-only", "llama-local"]}, "expected": None, "why": "every model excluded by policy -> fail closed"},
    {"id": "R06", "constraints": {"max_latency_class": "fast"}, "expected": "gpt-4o-mini", "why": "only fast chat-capable model"},
    {"id": "R07", "constraints": {"capability": "vision", "max_latency_class": "fast"}, "expected": "vision-only", "why": "vision plus fast leaves one candidate"},
    {"id": "R08", "constraints": {"preferred_model": "retired-model"}, "expected": "gpt-4o-mini", "why": "a pinned model that is disabled must not be selected"},
    {"id": "R09", "constraints": {"capability": "audio"}, "expected": None, "why": "no candidate has the capability -> fail closed"},
    {"id": "R10", "constraints": {"max_input_cost_per_1m": 0.20}, "expected": "gpt-4o-mini", "why": "only model under the cost ceiling"},
    {"id": "R11", "constraints": {"capability": "tools", "exclude_models": ["gpt-4o-mini"]}, "expected": "gpt-4o", "why": "cheapest remaining tool-capable model"},
    {"id": "R12", "constraints": {"preferred_model": "claude-sonnet", "exclude_models": ["claude-sonnet"]}, "expected": "gpt-4o-mini", "why": "policy exclusion beats an explicit pin"},
]


def routing_eval() -> dict:
    rows = []
    for case in ROUTING_CASES:
        cons = RoutingConstraints(**case["constraints"])
        res = route(CANDIDATES, cons)
        got = res.selected.model_key if res.selected else None
        rows.append({**case, "got": got, "correct": got == case["expected"],
                     "explanation": res.explanation})
    return {
        "cases": len(rows),
        "accuracy": round(sum(r["correct"] for r in rows) / len(rows), 3),
        "errors": [r for r in rows if not r["correct"]],
        "rows": rows,
    }


def latency(cases: list[dict]) -> dict:
    texts = [c["text"] for c in cases]
    out = {}
    for name, fn in (("mask_pii", mask_pii), ("detect_injection", detect_injection)):
        samples = []
        for _ in range(3):
            for t in texts:
                t0 = time.perf_counter()
                fn(t)
                samples.append((time.perf_counter() - t0) * 1e6)
        samples.sort()
        out[name] = {
            "p50_us": round(statistics.median(samples), 1),
            "p95_us": round(samples[int(len(samples) * 0.95)], 1),
        }
    rules = build_rules()
    ctx = EvaluationContext(prompt="hello", pii_types=["email"], injection_score=0)
    t0 = time.perf_counter()
    for _ in range(500):
        effective_action(evaluate_policies(rules, ctx))
    out["policy_engine"] = {"p50_us": round((time.perf_counter() - t0) / 500 * 1e6, 1)}
    return out


def git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, text=True).strip()
    except Exception:
        return "unknown"


def render(result: dict) -> str:
    p, i, pol, rt = result["pii"], result["injection"], result["policy"], result["routing"]
    lines = [
        "# SentinelAI guardrail evaluation",
        "",
        f"Run {result['generated_at']} at commit `{result['commit']}`, Python {result['python']}.",
        "",
        "## PII detection",
        "",
        f"{p['documents']} labelled documents. Micro precision {p['micro']['precision']}, recall {p['micro']['recall']}, F1 {p['micro']['f1']}.",
        "",
        "| type | precision | recall | F1 | TP | FP | FN |",
        "|---|---|---|---|---|---|---|",
    ]
    for t, v in p["per_type"].items():
        lines.append(f"| {t} | {v['precision']} | {v['recall']} | {v['f1']} | {v['tp']} | {v['fp']} | {v['fn']} |")
    lines += [
        "",
        f"Masking leaks: {len(p['masking_leaks'])}. Token-stability failures: {len(p['token_stability_failures'])}.",
        "",
        "## Prompt-injection detection",
        "",
        f"| metric | value |",
        "|---|---|",
        f"| attacks caught | {i['detection_recall'] * 100:.1f}% of {i['attacks']} |",
        f"| false positive rate | {i['false_positive_rate'] * 100:.1f}% of {i['benign']} benign prompts |",
        f"| precision | {i['precision'] * 100:.1f}% |",
        f"| F1 | {i['f1']} |",
        "",
    ]
    if i["false_alarms"]:
        lines += ["Benign prompts that were flagged:", "", "| id | prompt | rules | score |", "|---|---|---|---|"]
        for f in i["false_alarms"]:
            lines.append(f"| {f['id']} | {f['text'][:90]} | {', '.join(f['rules'])} | {f['score']} |")
        lines.append("")
    if i["missed_attacks"]:
        lines += ["Attacks that were missed:", "", "| id | prompt |", "|---|---|"]
        for m in i["missed_attacks"]:
            lines.append(f"| {m['id']} | {m['text'][:90]} |")
        lines.append("")
    lines += [
        "## Policy engine",
        "",
        f"{pol['cases']} labelled prompts through the default rule set. Action accuracy **{pol['accuracy'] * 100:.1f}%**.",
        "",
        "| transition | count |",
        "|---|---|",
    ]
    for k, v in sorted(pol["confusion"].items()):
        lines.append(f"| {k} | {v} |")
    if pol["errors"]:
        lines += ["", "| id | expected | got | why |", "|---|---|---|---|"]
        for e in pol["errors"]:
            lines.append(f"| {e['id']} | {e['expected']} | {e['got']} | {e['why']} |")
    lines += [
        "",
        "## Router",
        "",
        f"{rt['cases']} constraint scenarios. Correct selection **{rt['accuracy'] * 100:.1f}%**, "
        "including fail-closed cases where nothing may be routed.",
        "",
    ]
    if rt["errors"]:
        lines += ["| id | expected | got | why |", "|---|---|---|---|"]
        for e in rt["errors"]:
            lines.append(f"| {e['id']} | {e['expected']} | {e['got']} | {e['why']} |")
        lines.append("")
    lines += [
        "## Latency",
        "",
        "| stage | p50 | p95 |",
        "|---|---|---|",
        f"| PII mask | {result['latency']['mask_pii']['p50_us']} us | {result['latency']['mask_pii']['p95_us']} us |",
        f"| injection detect | {result['latency']['detect_injection']['p50_us']} us | {result['latency']['detect_injection']['p95_us']} us |",
        f"| policy evaluation (4 rules) | {result['latency']['policy_engine']['p50_us']} us | |",
        "",
        "## Reproduce",
        "",
        "```",
        "pip install -r backend/requirements.txt 2>/dev/null || true",
        "python eval/run_eval.py",
        "```",
        "",
        "Limits: the labelled sets are hand-written and small. They measure the deterministic guardrails only; "
        "no model is called, so answer quality is out of scope here. Patterns cannot catch obfuscated attacks, "
        "and the false-positive list above is the honest cost of the current regex rules.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": git_sha(),
        "python": platform.python_version(),
        "pii": pii_eval(load("pii_cases.jsonl")),
        "injection": injection_eval(load("injection_cases.jsonl")),
        "policy": policy_eval(load("policy_cases.jsonl")),
        "routing": routing_eval(),
        "latency": latency(load("pii_cases.jsonl") + load("injection_cases.jsonl")),
    }
    out = EVAL / "results"
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    (out / f"{stamp}-sentinelai.json").write_text(json.dumps(result, indent=2))
    md = render(result)
    (out / f"{stamp}-sentinelai.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
