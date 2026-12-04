"""Block 3.4 — build, validate and freeze baseline_manifest.yaml (Gate 4)."""
from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from .common import BENCH_DIR, CONFIG, HARNESS_DIR, ROOT, SLICES, load_yaml
from .preflight import check_lockfile, sha256_file, tree_sha256, verify_harness_pin

SHA1_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
ICT = timezone(timedelta(hours=7))


def harness_commit_sha(path: Path = HARNESS_DIR) -> dict:
    """Commit SHA of the team harness.
    * inside a git work tree whose top level is this lab folder: ``git rev-parse HEAD`` + ``dirty`` =
      (``git status --porcelain -- <path>`` non-empty), source "git";
    * otherwise (e.g. a zip hand-out, or the lab unpacked inside some unrelated outer repository whose HEAD says
      nothing about this harness): sha1 of the tree_sha256 string of the harness folder, source "content-sha1",
      dirty False.
    Return {"sha": 40-hex, "source": ..., "dirty": bool}."""
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=path, capture_output=True, text=True,
                             check=True).stdout.strip()
        if Path(top).resolve() != ROOT.resolve():
            raise subprocess.CalledProcessError(1, "git")
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=path, capture_output=True, text=True,
                             check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "."], cwd=path, capture_output=True,
                               text=True, check=True).stdout.strip() != ""
        if SHA1_RE.match(sha):
            return {"sha": sha, "source": "git", "dirty": dirty}
    except (OSError, subprocess.CalledProcessError):
        pass
    return {"sha": hashlib.sha1(tree_sha256(path).encode()).hexdigest(), "source": "content-sha1", "dirty": False}


def compute_budget_cap(full_run_cost_usd: float, sprint_plan: dict) -> float:
    """Hard budget cap for N21-N23 = full_run_cost x (sum of sprint full_runs + regression_runs) x (1 + safety_margin),
    rounded UP to the next cent (beware float noise: round to 6 decimals before the ceiling)."""
    runs = sum(int(v["full_runs"]) for v in sprint_plan["sprints"].values()) + int(sprint_plan.get("regression_runs", 0))
    total = full_run_cost_usd * runs * (1 + float(sprint_plan.get("safety_margin", 0.0)))
    cents = math.ceil(round(total * 100, 6))
    return round(cents / 100, 2)


def build_manifest(team_name: str, baseline: dict, exclusions: list[dict], k: int, n_trials: int,
                   harness: str = "team", simulator: str = "ref", model: str = "team",
                   frozen_at: str | None = None) -> dict:
    """Assemble the manifest following the template in the lab guide (same keys, same order).

    * benchmark.repo_commit_sha  <- PIN.json commit_sha (only if the tree hash still matches PIN.json, else raise)
    * benchmark.task_ids_sha256  <- sha256 of the ORIGINAL slices/retail_dev_task_ids.json (must match SHA256SUMS)
    * benchmark.total_tasks      <- number of ids in that file; also add evaluated_tasks (after exclusions)
    * harness.git_commit_sha     <- harness_commit_sha() (the team's own commit) + sha_source + dirty
    * harness.release_sha / release_tree_match <- agent_harness/PIN.json and verify_harness_pin(HARNESS_DIR)
    * harness.system_prompt_sha256 <- sha256 of the prompt file of the harness used for the baseline
    * models.*                   <- SNAPSHOT ids (never aliases) + params from config/models.yaml
    * protocol.hard_budget_cap_usd_n21_n23 <- compute_budget_cap(baseline full_run_cost_usd, sprint_plan)
    * baseline_metrics           <- rounded: rates 4 d.p., USD 4 d.p., seconds 2 d.p.
    * environment                <- python version, requirements.lock sha256 and the INSTALLED versions
                                    (check_lockfile); refuse to build if the lockfile check fails
    """
    registry = load_yaml(CONFIG / "models.yaml")
    guard = load_yaml(CONFIG / "eval_config.yaml")["guardrails"]
    pin = json.loads((BENCH_DIR / "PIN.json").read_text())
    rel = baseline["reliability"]
    econ = baseline["economics"]
    bench_tree = tree_sha256(BENCH_DIR)
    if bench_tree != pin["tree_sha256"]:
        raise ValueError(f"benchmark tree {bench_tree} does not match PIN.json {pin['tree_sha256']} — refusing to freeze")
    lock = check_lockfile(ROOT / "requirements.lock")
    if not lock["ok"]:
        raise ValueError("installed packages do not match requirements.lock: " + "; ".join(lock["mismatches"]))

    task_file = SLICES / "retail_dev_task_ids.json"
    task_sha = sha256_file(task_file)
    sums = {}
    for line in (SLICES / "SHA256SUMS").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            d, relpath = line.split(maxsplit=1)
            sums[relpath.lstrip("*")] = d.lower()
    if sums.get(task_file.name) != task_sha:
        raise ValueError(f"{task_file.name} sha256 {task_sha} does not match SHA256SUMS")
    data = json.loads(task_file.read_text(encoding="utf-8"))
    task_ids = data["task_ids"] if isinstance(data, dict) else data
    excluded = {e["id"] for e in exclusions}

    hsha = harness_commit_sha(HARNESS_DIR)
    hpin = json.loads((HARNESS_DIR / "PIN.json").read_text())
    hcheck = verify_harness_pin(HARNESS_DIR)
    prompt_path = ROOT / registry["harnesses"][harness]["system_prompt"]
    target, sim = registry["targets"][model], registry["simulators"][simulator]
    sprint_plan = load_yaml(CONFIG / "sprint_plan.yaml")
    cfg = load_yaml(CONFIG / "eval_config.yaml")

    return {
        "team_name": team_name,
        "milestone": "C-M1",
        "frozen_at": frozen_at or datetime.now(ICT).isoformat(timespec="seconds"),
        "benchmark": {
            "name": baseline["metadata"]["domain"],
            "upstream": pin.get("upstream"),
            "fork": pin.get("fork"),
            "version": pin.get("version"),
            "repo_commit_sha": pin["commit_sha"],
            "tree_sha256": bench_tree,
            "task_ids_file": "slices/retail_dev_task_ids.json",
            "task_ids_sha256": task_sha,
            "total_tasks": len(task_ids),
            "evaluated_tasks": len([t for t in task_ids if t not in excluded]),
            "clean_task_ids_file": "slices/retail_dev_clean_task_ids.json",
            "audit_exclusions": [{"id": e["id"], "reason": e["reason"],
                                  "trajectories": list(e.get("trajectories", []))} for e in exclusions],
            "checker": "strict end-state hash (tau2-bench-lite v" + str(pin.get("version")) + ")",
        },
        "harness": {
            "config": harness,
            "git_commit_sha": hsha["sha"],
            "sha_source": hsha["source"],
            "dirty": hsha["dirty"],
            "release": hpin.get("release"),
            "release_sha": hpin["release_sha"],
            "release_tree_sha256": hpin["tree_sha256"],
            "release_tree_match": hcheck["ok"],
            "system_prompt_file": registry["harnesses"][harness]["system_prompt"],
            "system_prompt_sha256": sha256_file(prompt_path),
        },
        "models": {
            "target_model": target["snapshot"],
            "target_params": dict(target.get("params", {})),
            "user_simulator": sim["snapshot"],
            "user_simulator_params": dict(sim.get("params", {})),
        },
        "protocol": {
            "k": int(k),
            "n_trials": int(n_trials),
            "trial_outcome": "status of the final attempt; error counts as fail",
            "seed": cfg.get("seed"),
            "max_turns": guard["max_turns"],
            "max_retries": guard["max_retries"],
            "request_timeout_sec": guard["request_timeout_sec"],
            "max_budget_usd_per_run": guard["max_budget_usd"],
            "hard_budget_cap_usd_n21_n23": compute_budget_cap(econ["full_run_cost_usd"], sprint_plan),
        },
        "baseline_metrics": {
            "N_tasks": rel["N_tasks"],
            "pass_1": round(rel["pass_1"], 4),
            "ci_95_pass_1": [round(x, 4) for x in rel["pass_1_wilson_ci"]],
            "pass_k": round(rel["pass_k"], 4),
            "ci_95_pass_k": [round(x, 4) for x in rel["pass_k_bootstrap_ci"]],
            "cost_per_solved_task_usd": round(econ["cost_per_solved_task_usd"], 4),
            "latency_per_solved_task_sec": round(econ["latency_per_solved_task_sec"], 2),
            "p50_latency_sec": round(econ["p50_latency_sec"], 2),
            "p95_latency_sec": round(econ["p95_latency_sec"], 2),
            "eval_overhead_usd": round(econ["eval_overhead_usd"], 4),
            "full_run_cost_usd": round(econ["full_run_cost_usd"], 4),
        },
        "environment": {
            "python": lock["python"],
            "requirements_lock": "requirements.lock",
            "requirements_lock_sha256": sha256_file(ROOT / "requirements.lock"),
            "packages": dict(lock["packages"]),
        },
    }


def validate_manifest(m: dict) -> list[str]:
    """Gate 4 checks. Return problems (empty == OK):
      * team_name set and not a template placeholder (contains '<' or '>');
      * frozen_at parses as ISO-8601 WITH a timezone offset;
      * benchmark.repo_commit_sha and harness.git_commit_sha are 40 lowercase hex;
        benchmark.task_ids_sha256 and harness.system_prompt_sha256 are 64 lowercase hex;
      * models.target_model / models.user_simulator present and contain neither 'latest' nor 'preview';
      * protocol: 1 <= k <= n_trials (ints) and hard_budget_cap_usd_n21_n23 > 0;
      * baseline_metrics: pass_1, pass_k in [0, 1]; ci_95_pass_k = [lo, hi] with lo <= pass_k <= hi;
        cost/latency/overhead values >= 0;
      * every audit_exclusions entry has id and reason in {Ambiguous-Instruction, Checker-Bug}.
      * harness.dirty is not True: a manifest frozen from uncommitted harness changes is not reproducible.
    """
    problems: list[str] = []
    if not isinstance(m, dict):
        return ["manifest is not a mapping"]

    def sect(name):
        v = m.get(name)
        if not isinstance(v, dict):
            problems.append(f"missing section '{name}'")
            return {}
        return v

    def num(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool)

    team = m.get("team_name")
    if not isinstance(team, str) or not team.strip() or "<" in team or ">" in team:
        problems.append(f"team_name not set or still a placeholder: {team!r}")
    fa = m.get("frozen_at")
    try:
        dt = datetime.fromisoformat(str(fa))
        if dt.tzinfo is None or dt.utcoffset() is None:
            problems.append(f"frozen_at has no timezone offset: {fa!r}")
    except (TypeError, ValueError):
        problems.append(f"frozen_at is not ISO-8601: {fa!r}")

    bench, harness, models = sect("benchmark"), sect("harness"), sect("models")
    protocol, bm = sect("protocol"), sect("baseline_metrics")
    for label, val, rx in [("benchmark.repo_commit_sha", bench.get("repo_commit_sha"), SHA1_RE),
                           ("harness.git_commit_sha", harness.get("git_commit_sha"), SHA1_RE),
                           ("benchmark.task_ids_sha256", bench.get("task_ids_sha256"), SHA256_RE),
                           ("harness.system_prompt_sha256", harness.get("system_prompt_sha256"), SHA256_RE)]:
        if not isinstance(val, str) or not rx.match(val):
            problems.append(f"{label} malformed: {val!r}")
    for key in ("target_model", "user_simulator"):
        v = models.get(key)
        if not isinstance(v, str) or not v:
            problems.append(f"models.{key} missing")
        elif "latest" in v.lower() or "preview" in v.lower():
            problems.append(f"models.{key} is a moving alias: {v!r}")

    k, n = protocol.get("k"), protocol.get("n_trials")
    if not (isinstance(k, int) and not isinstance(k, bool) and isinstance(n, int) and not isinstance(n, bool)
            and 1 <= k <= n):
        problems.append(f"protocol needs integers 1 <= k <= n_trials (k={k!r}, n_trials={n!r})")
    cap = protocol.get("hard_budget_cap_usd_n21_n23")
    if not num(cap) or cap <= 0:
        problems.append(f"protocol.hard_budget_cap_usd_n21_n23 must be > 0: {cap!r}")

    p1, pk, ci = bm.get("pass_1"), bm.get("pass_k"), bm.get("ci_95_pass_k")
    for label, v in (("pass_1", p1), ("pass_k", pk)):
        if not num(v) or not 0 <= v <= 1:
            problems.append(f"baseline_metrics.{label} not in [0, 1]: {v!r}")
    if not (isinstance(ci, (list, tuple)) and len(ci) == 2 and all(num(x) for x in ci)):
        problems.append(f"baseline_metrics.ci_95_pass_k must be [lo, hi]: {ci!r}")
    elif num(pk) and not ci[0] <= pk <= ci[1]:
        problems.append(f"baseline_metrics.ci_95_pass_k {ci} does not contain pass_k {pk}")
    for key, v in bm.items():
        if any(t in key for t in ("cost", "latency", "overhead")) and (not num(v) or v < 0):
            problems.append(f"baseline_metrics.{key} must be a number >= 0: {v!r}")

    excl = bench.get("audit_exclusions", [])
    if not isinstance(excl, list):
        problems.append("benchmark.audit_exclusions must be a list")
    else:
        for e in excl:
            if not isinstance(e, dict) or not e.get("id") or e.get("reason") not in ("Ambiguous-Instruction",
                                                                                     "Checker-Bug"):
                problems.append(f"invalid audit exclusion entry: {e!r}")
    if harness.get("dirty") is True:
        problems.append("harness.dirty is True: commit the harness before freezing")
    return problems


def write_manifest(m: dict, path: Path) -> None:
    problems = validate_manifest(m)
    if problems:
        raise ValueError("manifest invalid:\n - " + "\n - ".join(problems))
    path.write_text("# Frozen baseline contract — Milestone C-M1. Do NOT edit by hand after the freeze.\n"
                    + yaml.safe_dump(m, sort_keys=False, allow_unicode=True), encoding="utf-8")
