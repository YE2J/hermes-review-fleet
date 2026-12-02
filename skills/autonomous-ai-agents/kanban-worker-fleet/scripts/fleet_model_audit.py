#!/usr/bin/env python3
"""Audit which model each Hermes profile is actually running.

Prints, per profile: the CONFIGURED model (config.yaml model.default /
model.provider) next to the model each call was actually BILLED to
(per-profile state.db -> session_model_usage), plus whether the session ran
on a fallback provider (sessions.model_config.gateway_runtime.fallback_active).

Usage:
    python3 fleet_model_audit.py                # all profiles
    python3 fleet_model_audit.py solution-strategist    # one profile
    python3 fleet_model_audit.py --json         # machine-readable

Why this exists: "I am model X" is a self-report and is routinely stale
(context memory lines outrank the live config). The authoritative record of
what actually answered is session_model_usage in the profile's own state.db
— the MAIN state.db only holds the default profile's sessions, so a worker
never shows up there.

Reads only. Never copies or writes state.db (multi-hundred-MB).
"""

import glob
import json
import os
import re
import sqlite3
import sys

HERMES = os.path.expanduser("~/.hermes")


def profile_dirs():
    """Yield (name, config_path, state_db_path) for every profile."""
    main_cfg = os.path.join(HERMES, "config.yaml")
    if os.path.exists(main_cfg):
        yield "default", main_cfg, os.path.join(HERMES, "state.db")
    for cfg in sorted(glob.glob(os.path.join(HERMES, "profiles", "*", "config.yaml"))):
        name = os.path.basename(os.path.dirname(cfg))
        yield name, cfg, os.path.join(HERMES, "profiles", name, "state.db")


def configured_model(cfg_path):
    """Read model.default / model.provider / model.base_url from config.yaml.

    Uses a YAML parser when available; falls back to a targeted text scan
    because macOS grep/awk have no \\s and silently fail on it.
    """
    try:
        import yaml  # type: ignore

        with open(cfg_path, encoding="utf-8") as fh:
            m = (yaml.safe_load(fh) or {}).get("model") or {}
        return m.get("default"), m.get("provider"), m.get("base_url") or ""
    except Exception:
        pass

    default = provider = base = ""
    in_model = False
    try:
        with open(cfg_path, encoding="utf-8") as fh:
            for line in fh:
                if re.match(r"^model:\s*$", line):
                    in_model = True
                    continue
                if in_model:
                    if line.strip() and not line[:1].isspace():
                        break
                    m = re.match(r"^\s+(default|provider|base_url):\s*(.*)$", line)
                    if m:
                        val = m.group(2).strip().strip("'\"")
                        if m.group(1) == "default":
                            default = val
                        elif m.group(1) == "provider":
                            provider = val
                        else:
                            base = val
    except Exception:
        pass
    return default, provider, base


def actual_model(db_path, limit=5):
    """Return (per-call model rows, latest session model, fallback_active)."""
    if not os.path.exists(db_path):
        return [], None, None
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    except Exception:
        return [], None, None
    try:
        rows = list(
            con.execute(
                "select model, billing_provider, api_call_count, last_seen "
                "from session_model_usage order by last_seen desc limit ?",
                (limit,),
            )
        )
        srow = con.execute(
            "select model, model_config from sessions "
            "order by last_activity_at desc limit 1"
        ).fetchone()
    except Exception:
        return [], None, None
    finally:
        con.close()

    session_model = srow[0] if srow else None
    fallback = None
    if srow and srow[1]:
        m = re.search(r'"fallback_active"\s*:\s*(true|false)', srow[1])
        if m:
            fallback = m.group(1) == "true"
    return rows, session_model, fallback


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    as_json = "--json" in sys.argv
    only = set(args)

    out = []
    for name, cfg, db in profile_dirs():
        if only and name not in only:
            continue
        c_model, c_provider, c_base = configured_model(cfg)
        rows, s_model, fallback = actual_model(db)
        billed = {}
        for m, prov, calls, ts in rows:
            billed.setdefault((m, prov), 0)
            billed[(m, prov)] += calls
        out.append(
            {
                "profile": name,
                "configured_model": c_model,
                "configured_provider": c_provider,
                "configured_base_url": c_base,
                "session_model": s_model,
                "fallback_active": fallback,
                "billed": [
                    {"model": m, "provider": p, "api_calls": n}
                    for (m, p), n in sorted(billed.items(), key=lambda kv: -kv[1])
                ],
                "config_matches_billing": bool(c_model)
                and any(m == c_model for (m, _p) in billed),
            }
        )

    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return

    if not out:
        print("no profiles found")
        return

    for r in out:
        flag = "OK " if r["config_matches_billing"] else "!! "
        print(f"{flag}{r['profile']}")
        print(f"    config : {r['configured_model']} / {r['configured_provider']}"
              f"{'  base_url=' + r['configured_base_url'] if r['configured_base_url'] else ''}")
        print(f"    session: {r['session_model']}  fallback_active={r['fallback_active']}")
        if r["billed"]:
            for b in r["billed"]:
                print(f"    billed : {b['model']} / {b['provider']}  ({b['api_calls']} calls)")
        else:
            print("    billed : (no session_model_usage rows yet)")
        print()

    # Distinct-model count: N agents != N models.
    models = set()
    for r in out:
        for b in r["billed"]:
            models.add((b["model"], b["provider"]))
    print(f"members={len(out)}  distinct (model, provider) pairs actually used={len(models)}")
    for m in sorted(models):
        print(f"    {m[0]} / {m[1]}")


if __name__ == "__main__":
    main()
