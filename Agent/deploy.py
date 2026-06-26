"""
Deploys (creates or updates) the Vapi assistant from:
  - backend/app/prompts/system_prompt.txt  (the prompt -- lives in backend/
    next to the tool implementations it describes, not duplicated here)
  - tools.json            (tool JSON schemas, in this directory)
  - assistant_config.json (voice/model/transcriber config, in this directory)

This exists so the agent config is version-controlled and reproducible from
the repo, instead of living only as manual edits in the Vapi dashboard that
nobody can diff or re-run.

Usage:
  1. pip install -r requirements.txt
  2. Copy .env.example to .env and fill in VAPI_API_KEY and BACKEND_URL
  3. python deploy.py                  -> creates a new assistant, prints its ID
  4. python deploy.py <assistant_id>   -> updates that existing assistant instead

After creating the assistant, buy/assign a phone number to it in the Vapi
dashboard (Phone Numbers tab -> Buy Number -> assign this assistant), since
number provisioning involves billing and is left as a manual one-click step
rather than scripted here.

After that, save the assistant ID into evaluation/.env as VAPI_ASSISTANT_ID
so evaluation/evaluator.py can drive it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv
import os

load_dotenv()

VAPI_API_KEY = os.environ.get("VAPI_API_KEY")
BACKEND_URL = os.environ.get("BACKEND_URL")  # e.g. https://your-app.up.railway.app

if not VAPI_API_KEY or not BACKEND_URL:
    print("Set VAPI_API_KEY and BACKEND_URL in agent/.env first.")
    sys.exit(1)

HEADERS = {"Authorization": f"Bearer {VAPI_API_KEY}", "Content-Type": "application/json"}
BASE = "https://api.vapi.ai"

SYSTEM_PROMPT_PATH = Path(__file__).parent.parent / "backend" / "app" / "prompts" / "system_prompt.txt"


def load_system_prompt() -> str:
    with open(SYSTEM_PROMPT_PATH) as f:
        return f.read()


def load_tools() -> list[dict]:
    with open(Path(__file__).parent / "tools.json") as f:
        raw = f.read().replace("BACKEND_URL_PLACEHOLDER", BACKEND_URL)
    return json.loads(raw)


def load_assistant_config() -> dict:
    with open(Path(__file__).parent / "assistant_config.json") as f:
        raw = f.read().replace("BACKEND_URL_PLACEHOLDER", BACKEND_URL)
    config = json.loads(raw)
    # Strip our own documentation comments (Vapi's API doesn't expect them)
    config = {k: v for k, v in config.items() if not k.startswith("_comment")}
    for section in ("model", "voice", "transcriber", "startSpeakingPlan"):
        if section in config and isinstance(config[section], dict):
            config[section] = {k: v for k, v in config[section].items() if not k.startswith("_comment")}
    return config


def create_tools(tool_defs: list[dict]) -> list[str]:
    """Vapi requires tools to be created as standalone objects, then referenced
    by ID in the assistant. Returns the list of created tool IDs."""
    tool_ids = []
    for tool in tool_defs:
        r = httpx.post(f"{BASE}/tool", headers=HEADERS, json=tool, timeout=30)
        if r.status_code >= 300:
            print(f"Failed to create tool {tool['function']['name']}: {r.status_code} {r.text}")
            sys.exit(1)
        tool_ids.append(r.json()["id"])
        print(f"Created tool: {tool['function']['name']} -> {r.json()['id']}")
    return tool_ids


def build_assistant_payload() -> dict:
    config = load_assistant_config()
    config["model"]["systemPrompt"] = load_system_prompt()
    return config


def main() -> None:
    tool_defs = load_tools()
    tool_ids = create_tools(tool_defs)

    payload = build_assistant_payload()
    payload["model"]["toolIds"] = tool_ids

    if len(sys.argv) > 1:
        assistant_id = sys.argv[1]
        r = httpx.patch(f"{BASE}/assistant/{assistant_id}", headers=HEADERS, json=payload, timeout=30)
        action = "Updated"
    else:
        r = httpx.post(f"{BASE}/assistant", headers=HEADERS, json=payload, timeout=30)
        action = "Created"

    if r.status_code >= 300:
        print(f"Failed: {r.status_code} {r.text}")
        sys.exit(1)

    data = r.json()
    print(f"\n{action} assistant: {data['id']}")
    print("\nNext step: in the Vapi dashboard, go to Phone Numbers -> Buy Number,")
    print(f"then assign assistant {data['id']} to that number to make it callable.")
    print("\nSave this assistant ID into evaluation/.env as VAPI_ASSISTANT_ID for the eval harness.")


if __name__ == "__main__":
    main()
    