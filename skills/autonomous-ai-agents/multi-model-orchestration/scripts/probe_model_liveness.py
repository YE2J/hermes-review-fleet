#!/usr/bin/env python3
"""Probe every model ID configured across the fleet with a REAL 1-token chat completion.

Why this exists: `hermes doctor` only checks each provider's /models endpoint for
reachability, so it reports OK even when the account has no balance (429) or the
model ID was retired (400). Only a real inference call settles it.

Usage:
    python3 probe_model_liveness.py                    # probe the configured fleet
    python3 probe_model_liveness.py --model mimo-v2.6-flash --provider xiaomi
    python3 probe_model_liveness.py --list             # print discovered IDs, probe nothing

Exit code: 0 if every probed ID is alive, 1 if any failed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

HERMES = os.path.expanduser("~/.hermes")

# provider -> (default base_url, env var candidates, style)
# style "openai" -> POST {base}/chat/completions ; "anthropic" -> POST {base}/v1/messages
PROVIDERS = {
    "deepseek": ("https://api.deepseek.com/v1", ["DEEPSEEK_API_KEY"], "openai"),
    "zai": ("https://api.z.ai/api/paas/v4", ["GLM_API_KEY", "ZAI_API_KEY"], "openai"),
    "kimi-coding-cn": ("https://api.moonshot.cn/v1", ["KIMI_CN_API_KEY"], "openai"),
    "xiaomi": ("https://api.xiaomimimo.com/v1", ["XIAOMI_API_KEY"], "openai"),
    "minimax-cn": ("https://api.minimaxi.com/anthropic", ["MINIMAX_CN_API_KEY"], "anthropic"),
    "alibaba-coding-plan": (
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        ["ALIBABA_CODING_PLAN_API_KEY"],
        "openai",
    ),
}

# env base_url overrides win over the provider default (same key may 401 on one site)
BASE_URL_ENV = {
    "alibaba-coding-plan": "ALIBABA_CODING_PLAN_BASE_URL",
    "minimax-cn": "MINIMAX_CN_BASE_URL",
    "xiaomi": "XIAOMI_BASE_URL",
    "zai": "GLM_BASE_URL",
    "kimi-coding-cn": "KIMI_CN_BASE_URL",
    "deepseek": "DEEPSEEK_BASE_URL",
}

PROMPT = "只回复OK"


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    path = os.path.join(HERMES, ".env")
    if not os.path.exists(path):
        return env
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def base_url_for(provider: str, env: dict[str, str]) -> str:
    override = BASE_URL_ENV.get(provider)
    if override and env.get(override):
        return env[override].rstrip("/")
    return PROVIDERS[provider][0].rstrip("/")


def key_for(provider: str, env: dict[str, str]) -> str | None:
    for name in PROVIDERS[provider][1]:
        if env.get(name):
            return env[name]
    return None


def probe(provider: str, model: str, env: dict[str, str]) -> tuple[str, str]:
    """-> (status, detail). status is OK / 429 / 400 / 401 / ERR."""
    if provider not in PROVIDERS:
        return "SKIP", f"unknown provider {provider}"
    key = key_for(provider, env)
    if not key:
        return "ERR", "no key in ~/.hermes/.env"
    base = base_url_for(provider, env)
    style = PROVIDERS[provider][2]

    if style == "anthropic":
        url = base + "/v1/messages"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
        }
        body = {"model": model, "max_tokens": 64, "messages": [{"role": "user", "content": PROMPT}]}
    else:
        url = base + "/chat/completions"
        headers = {"Content-Type": "application/json", "Authorization": "Bearer " + key}
        body = {
            "model": model,
            "max_tokens": 64,
            "messages": [{"role": "user", "content": PROMPT}],
        }

    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            data = json.loads(r.read().decode())
            if style == "anthropic":
                text = "".join(b.get("text", "") for b in data.get("content", []))
            else:
                text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            return "OK", f"{base} | content={text[:40]!r}"
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = json.loads(e.read().decode()).get("error", {}).get("message", "")[:110]
        except Exception:
            pass
        return str(e.code), f"{base} | {detail}"
    except Exception as e:
        return "ERR", f"{base} | {str(e)[:110]}"


def discover(env: dict[str, str]) -> list[tuple[str, str]]:
    """Collect (provider, model) pairs from config.yaml, worker profiles and the MOA preset."""
    found: list[tuple[str, str]] = []

    def add_from_cfg(path: str) -> None:
        try:
            import yaml  # type: ignore
        except ImportError:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                cfg = yaml.safe_load(fh) or {}
        except Exception:
            return
        m = cfg.get("model") or {}
        if m.get("provider") and m.get("default"):
            found.append((str(m["provider"]), str(m["default"])))
        moa = ((cfg.get("moa") or {}).get("presets") or {})
        for preset in moa.values():
            if not isinstance(preset, dict):
                continue
            for slot in preset.get("reference_models") or []:
                if isinstance(slot, dict) and slot.get("provider"):
                    found.append((str(slot["provider"]), str(slot.get("model"))))
            agg = preset.get("aggregator") or {}
            if isinstance(agg, dict) and agg.get("provider"):
                found.append((str(agg["provider"]), str(agg.get("model"))))
        dl = cfg.get("delegation") or {}
        if dl.get("provider") and dl.get("model"):
            found.append((str(dl["provider"]), str(dl["model"])))

    add_from_cfg(os.path.join(HERMES, "config.yaml"))
    profiles = os.path.join(HERMES, "profiles")
    if os.path.isdir(profiles):
        for name in sorted(os.listdir(profiles)):
            p = os.path.join(profiles, name, "config.yaml")
            if os.path.exists(p):
                add_from_cfg(p)

    seen, out = set(), []
    for pair in found:
        if pair not in seen:
            seen.add(pair)
            out.append(pair)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider")
    ap.add_argument("--model")
    ap.add_argument("--list", action="store_true", help="print discovered IDs, probe nothing")
    args = ap.parse_args()

    env = load_env()
    if args.model:
        pairs = [(args.provider or "", args.model)]
    else:
        pairs = discover(env)

    if args.list:
        for provider, model in pairs:
            print(f"{provider}\t{model}")
        return 0

    print(f"probing {len(pairs)} model ID(s)\n")
    failures = []
    for provider, model in pairs:
        status, detail = probe(provider, model, env)
        flag = ""
        if status == "OK":
            print(f"  OK   {provider}:{model}")
        else:
            print(f"  {status:4s} {provider}:{model}  {detail}")
            failures.append((provider, model, status))
            continue
        print(f"       {detail}")

    print()
    if failures:
        print("FAILED:")
        for provider, model, status in failures:
            print(f"  - {provider}:{model} -> {status}")
        print("  429 = account balance exhausted (user must recharge)")
        print("  400 = model ID retired / unsupported (pick a current ID from /models)")
        return 1
    print("all probed IDs alive")
    return 0


if __name__ == "__main__":
    sys.exit(main())
