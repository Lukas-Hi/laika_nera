"""Push the local Laika system prompt AND knowledge base to the live ElevenLabs agent.

Reads SYSTEM_PROMPT from backend/agent_prompt.py and PATCHes it onto the
ElevenLabs Conversational AI agent identified by ELEVENLABS_AGENT_ID.

Also reads backend/knowledge/laika_kb.md, creates-or-updates a KB document
via /v1/convai/knowledge-base, and attaches it to the agent.

Usage:
    python -m backend.sync_agent                # push prompt + KB
    python -m backend.sync_agent --dry-run      # show diff without pushing
    python -m backend.sync_agent --show         # print current remote state and exit
    python -m backend.sync_agent --prompt-only  # sync prompt only (skip KB)
    python -m backend.sync_agent --kb-only      # sync KB only (skip prompt)

Env vars required: ELEVENLABS_API_KEY, ELEVENLABS_AGENT_ID
"""
from __future__ import annotations

import argparse
import os
import sys
from difflib import unified_diff
from pathlib import Path

import httpx
from dotenv import load_dotenv

from backend.agent_prompt import SYSTEM_PROMPT

load_dotenv()

API_BASE = "https://api.elevenlabs.io/v1/convai"
AGENTS_BASE = f"{API_BASE}/agents"
KB_BASE = f"{API_BASE}/knowledge-base"

_KB_DIR = Path(__file__).parent / "knowledge"
_KB_FILE = _KB_DIR / "laika_kb.md"
_KB_DOC_ID_FILE = _KB_DIR / ".kb_doc_id"
_KB_DOC_NAME = "laika_kb"


# ── Shared helpers ────────────────────────────────────────────────────────────

def _client() -> httpx.Client:
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    if not api_key:
        sys.exit("ELEVENLABS_API_KEY not set")
    return httpx.Client(
        timeout=30.0,
        headers={"xi-api-key": api_key, "Content-Type": "application/json"},
    )


def _agent_id() -> str:
    agent_id = os.environ.get("ELEVENLABS_AGENT_ID")
    if not agent_id:
        sys.exit("ELEVENLABS_AGENT_ID not set")
    return agent_id


# ── Prompt sync ───────────────────────────────────────────────────────────────

def fetch_remote_prompt(client: httpx.Client, agent_id: str) -> str:
    r = client.get(f"{AGENTS_BASE}/{agent_id}")
    r.raise_for_status()
    data = r.json()
    return (
        data.get("conversation_config", {})
        .get("agent", {})
        .get("prompt", {})
        .get("prompt", "")
    )


def push_prompt(client: httpx.Client, agent_id: str, prompt: str) -> None:
    body = {
        "conversation_config": {
            "agent": {"prompt": {"prompt": prompt}}
        }
    }
    r = client.patch(f"{AGENTS_BASE}/{agent_id}", json=body)
    r.raise_for_status()


# ── KB document helpers ───────────────────────────────────────────────────────

def _load_kb_text() -> str:
    """Read the local laika_kb.md file."""
    if not _KB_FILE.exists():
        sys.exit(f"KB file not found: {_KB_FILE}")
    return _KB_FILE.read_text(encoding="utf-8")


def _load_saved_doc_id() -> str | None:
    """Load a previously-saved KB document ID from the sidecar file."""
    if _KB_DOC_ID_FILE.exists():
        doc_id = _KB_DOC_ID_FILE.read_text(encoding="utf-8").strip()
        if doc_id:
            return doc_id
    return None


def _save_doc_id(doc_id: str) -> None:
    """Persist the KB document ID to the sidecar file."""
    _KB_DOC_ID_FILE.write_text(doc_id + "\n", encoding="utf-8")


def search_kb_by_name(client: httpx.Client, name: str) -> str | None:
    """Search the account KB for a document matching *name*. Returns its ID or None."""
    r = client.get(KB_BASE, params={"search": name, "page_size": 5})
    r.raise_for_status()
    docs = r.json().get("documents", [])
    for doc in docs:
        if doc.get("name") == name:
            return doc["id"]
    return None


def create_kb_doc(client: httpx.Client, text: str, name: str) -> str:
    """Create a new KB text document. Returns the new document ID."""
    r = client.post(
        f"{KB_BASE}/text",
        json={"text": text, "name": name},
    )
    r.raise_for_status()
    doc_id = r.json()["id"]
    return doc_id


def update_kb_doc(client: httpx.Client, doc_id: str, text: str) -> bool:
    """Update an existing KB document's content. Returns True on success, False on 404."""
    r = client.patch(
        f"{KB_BASE}/{doc_id}",
        json={"content": text},
    )
    if r.status_code == 404:
        return False
    r.raise_for_status()
    return True


# ── Attach KB to agent ────────────────────────────────────────────────────────

def fetch_agent_kb_list(client: httpx.Client, agent_id: str) -> list[dict]:
    """Return the current knowledge_base locator list from the remote agent."""
    r = client.get(f"{AGENTS_BASE}/{agent_id}")
    r.raise_for_status()
    return (
        r.json()
        .get("conversation_config", {})
        .get("agent", {})
        .get("prompt", {})
        .get("knowledge_base", [])
    )


def attach_kb_to_agent(
    client: httpx.Client,
    agent_id: str,
    doc_id: str,
    doc_name: str,
) -> None:
    """Ensure the KB document is in the agent's knowledge_base list (idempotent)."""
    existing = fetch_agent_kb_list(client, agent_id)

    # Check if already attached
    for loc in existing:
        if loc.get("id") == doc_id:
            print(f"  KB doc {doc_id} already attached to agent — skipping.")
            return

    # Build updated list: keep existing entries, add ours
    locator = {
        "type": "text",
        "name": doc_name,
        "id": doc_id,
        "usage_mode": "auto",
    }
    updated = existing + [locator]

    body = {
        "conversation_config": {
            "agent": {"prompt": {"knowledge_base": updated}}
        }
    }
    r = client.patch(f"{AGENTS_BASE}/{agent_id}", json=body)
    r.raise_for_status()
    print(f"  Attached KB doc {doc_id} to agent {agent_id}.")


# ── Orchestration ─────────────────────────────────────────────────────────────

def sync_prompt(client: httpx.Client, agent_id: str, *, dry_run: bool) -> None:
    """Diff and push the system prompt."""
    remote = fetch_remote_prompt(client, agent_id)

    if remote == SYSTEM_PROMPT:
        print("Prompt: already in sync — nothing to do.")
        return

    diff = unified_diff(
        remote.splitlines(),
        SYSTEM_PROMPT.splitlines(),
        fromfile="remote",
        tofile="local",
        lineterm="",
    )
    print("── Prompt diff ──")
    print("\n".join(diff))

    if dry_run:
        print("\n[dry-run] prompt not pushed.")
        return

    push_prompt(client, agent_id, SYSTEM_PROMPT)
    print(f"\nPushed updated prompt to agent {agent_id}.")


def sync_kb(client: httpx.Client, agent_id: str, *, dry_run: bool) -> None:
    """Create-or-update the KB document and attach it to the agent."""
    local_text = _load_kb_text()
    doc_id = _load_saved_doc_id()

    print(f"KB file: {_KB_FILE} ({len(local_text)} chars)")
    if doc_id:
        print(f"Saved doc ID: {doc_id}")

    if dry_run:
        if doc_id:
            print(f"[dry-run] would PATCH KB doc {doc_id} with {len(local_text)} chars")
        else:
            print(f"[dry-run] would CREATE KB doc '{_KB_DOC_NAME}' with {len(local_text)} chars")
        print("[dry-run] would attach KB doc to agent")
        return

    # ── Create or update ──────────────────────────────────────────────────
    if doc_id:
        ok = update_kb_doc(client, doc_id, local_text)
        if ok:
            print(f"  Updated KB doc {doc_id}.")
        else:
            print(f"  KB doc {doc_id} not found (404) — will re-create.")
            doc_id = None  # fall through to create

    if not doc_id:
        # Try to find an existing doc by name before creating a duplicate
        doc_id = search_kb_by_name(client, _KB_DOC_NAME)
        if doc_id:
            print(f"  Found existing KB doc by name: {doc_id} — updating.")
            update_kb_doc(client, doc_id, local_text)
        else:
            doc_id = create_kb_doc(client, local_text, _KB_DOC_NAME)
            print(f"  Created new KB doc: {doc_id}")

        _save_doc_id(doc_id)
        print(f"  Saved doc ID to {_KB_DOC_ID_FILE}")

    # ── Attach to agent ───────────────────────────────────────────────────
    attach_kb_to_agent(client, agent_id, doc_id, _KB_DOC_NAME)


def show_remote(client: httpx.Client, agent_id: str) -> None:
    """Print current remote prompt and KB info."""
    print("── Remote prompt ──")
    print(fetch_remote_prompt(client, agent_id))

    print("\n── Remote KB docs on agent ──")
    kb_list = fetch_agent_kb_list(client, agent_id)
    if not kb_list:
        print("  (none attached)")
    for loc in kb_list:
        print(f"  • {loc.get('name', '?')}  id={loc.get('id', '?')}  "
              f"type={loc.get('type', '?')}  mode={loc.get('usage_mode', '?')}")

    saved = _load_saved_doc_id()
    if saved:
        print(f"\nLocal .kb_doc_id: {saved}")
    else:
        print("\nLocal .kb_doc_id: (not set)")


# ── CLI ───────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync Laika system prompt and KB to ElevenLabs agent."
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="show diff / plan without pushing")
    parser.add_argument("--show", action="store_true",
                        help="print current remote state and exit")
    parser.add_argument("--prompt-only", action="store_true",
                        help="sync system prompt only (skip KB)")
    parser.add_argument("--kb-only", action="store_true",
                        help="sync KB document only (skip prompt)")
    args = parser.parse_args()

    if args.prompt_only and args.kb_only:
        sys.exit("Cannot use --prompt-only and --kb-only together.")

    agent_id = _agent_id()
    with _client() as client:
        if args.show:
            show_remote(client, agent_id)
            return

        do_prompt = not args.kb_only
        do_kb = not args.prompt_only

        if do_prompt:
            sync_prompt(client, agent_id, dry_run=args.dry_run)

        if do_kb:
            if do_prompt:
                print()  # visual separator
            sync_kb(client, agent_id, dry_run=args.dry_run)

    print("\nDone.")


if __name__ == "__main__":
    main()
