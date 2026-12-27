"""Check one synthetic question per model. Offline unless explicitly given --real."""
import argparse
import os
from dataclasses import replace

import httpx

from agents.sarvam.client import (
    SarvamClient, SarvamConfig, _estimate_prompt_tokens, estimate_llm_cost_paise,
)
from agents.sarvam.spend_cap import InMemorySpendCapStore, SpendCapExceededError
from .planning import PRISM_ROUTES, _parse_tool_calls
from .tools import READ_ONLY_TOOL_SCHEMAS

QUESTION = "Please find recurring leaks in my spending."
MESSAGES = [{"role": "user", "content": QUESTION + " Call the matching tool only. No amounts."}]
PRIMARY_TOKENS = 512
BACKUP_TOKENS = 128


def _fake(request):
    if request.url.path == "/v2/systemone":
        return httpx.Response(200, json={"answers": {"intent": {"probabilities": {"leaks": 1}}}})
    call = {"function": {"name": "get_leaks", "arguments": "{}"}}
    return httpx.Response(200, json={"choices": [{"message": {"tool_calls": [call]}}]})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real", action="store_true", help="Use approved live calls and the shared PostgreSQL cap")
    real = parser.parse_args(argv).real
    cfg = replace(SarvamConfig.from_env(), max_retries=0) if real else SarvamConfig(api_key="offline")
    rates = dict(input_paise_per_1m=cfg.backup_llm_input_paise_per_1m,
                 output_paise_per_1m=cfg.backup_llm_output_paise_per_1m)
    prompt = _estimate_prompt_tokens(MESSAGES, READ_ONLY_TOOL_SCHEMAS)
    estimate = (cfg.prism_estimated_cost_paise + estimate_llm_cost_paise(prompt, PRIMARY_TOKENS)
                + estimate_llm_cost_paise(prompt, BACKUP_TOKENS, **rates))
    print(f"{'Real' if real else 'Fake'} check. Estimated total {estimate} paise.", flush=True)
    if real:
        from api.db import Settings
        from api.spend_cap import PostgresSpendCapStore

        cap = int(os.getenv("SARVAM_DAILY_CAP_PAISE", "0"))
        if not cfg.api_key or not os.getenv("DATABASE_URL") or cap < estimate:
            print("Missing credentials, database or sufficient daily budget.")
            return 1
        budget = PostgresSpendCapStore(Settings.from_env(), cap)
        transport = None
    else:
        budget = InMemorySpendCapStore(daily_cap_paise=estimate)
        transport = httpx.MockTransport(_fake)

    failed = False
    with SarvamClient(cfg, spend_cap=budget, transport=transport) as client:
        for model in (cfg.prism_model, cfg.llm_model, cfg.backup_llm_model):
            try:
                if model == cfg.prism_model:
                    probs = client.decide(QUESTION, PRISM_ROUTES)
                    ok = probs.get("leaks", 0) >= 0.55
                else:
                    options = dict(reasoning_effort="none", **rates) if model == cfg.backup_llm_model else {}
                    tokens = BACKUP_TOKENS if model == cfg.backup_llm_model else PRIMARY_TOKENS
                    result = client.chat_completion(MESSAGES, tools=READ_ONLY_TOOL_SCHEMAS,
                                                    max_tokens=tokens, model=model, **options)
                    ok = _parse_tool_calls(result) == [("get_leaks", {})]
            except SpendCapExceededError:
                print("Daily budget reached. Stopping.")
                return 1
            except Exception:
                ok = False
            print(model, "PASS" if ok else "FAIL")
            failed |= not ok
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
