#!/usr/bin/env python3
"""
RTC Reward Action — award.py
Runs inside GitHub Actions when a PR is merged.
Discovers the contributor's RTC wallet, then sends the configured amount.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
import urllib.error
import ssl

# ─── Config from env ──────────────────────────────────────────────────────────
NODE_URL      = os.environ["NODE_URL"].rstrip("/")
AMOUNT        = float(os.environ.get("AMOUNT", "5"))
WALLET_FROM   = os.environ["WALLET_FROM"]
ADMIN_KEY     = os.environ["ADMIN_KEY"]
DRY_RUN       = os.environ.get("DRY_RUN", "false").lower() in ("true", "1", "yes")
FALLBACK_WALLET = os.environ.get("FALLBACK_WALLET", "")
PR_BODY       = os.environ.get("PR_BODY", "")
PR_AUTHOR     = os.environ.get("PR_AUTHOR", "")
PR_NUMBER     = os.environ.get("PR_NUMBER", "")
GH_TOKEN      = os.environ.get("GH_TOKEN", "")
REPO          = os.environ.get("GITHUB_REPOSITORY", "")

# SSL context — node uses self-signed cert
SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE


def set_output(name: str, value: str) -> None:
    """Write a GitHub Actions output variable."""
    gh_output = os.environ.get("GITHUB_OUTPUT")
    if gh_output:
        with open(gh_output, "a") as f:
            f.write(f"{name}={value}\n")
    else:
        print(f"::set-output name={name}::{value}")


def fail(msg: str) -> None:
    print(f"::error::{msg}", flush=True)
    sys.exit(1)


def log(msg: str) -> None:
    print(msg, flush=True)


# ─── Wallet discovery ─────────────────────────────────────────────────────────

WALLET_PATTERNS = [
    r"rtc[_-]wallet\s*[:=]\s*([A-Za-z0-9_\-]{3,64})",
    r"wallet\s*[:=]\s*([A-Za-z0-9_\-]{3,64})",
    r"(?:pay|reward|send)\s+(?:to\s+)?([A-Za-z0-9_\-]{3,64})",
]


def find_wallet_in_text(text: str) -> str | None:
    """Extract a wallet name/address from free text."""
    for pattern in WALLET_PATTERNS:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            return m.group(1)
    return None


def find_wallet_in_file(repo_path: str = ".") -> str | None:
    """Look for a .rtc-wallet file in the repository root."""
    wallet_file = os.path.join(repo_path, ".rtc-wallet")
    try:
        with open(wallet_file) as f:
            content = f.read().strip()
            # File may contain just the wallet name, or key=value pairs
            m = re.match(r"^([A-Za-z0-9_\-]{3,64})$", content)
            if m:
                return m.group(1)
            # Try key=value
            kv = find_wallet_in_text(content)
            if kv:
                return kv
    except FileNotFoundError:
        pass
    return None


def resolve_wallet() -> str:
    """
    Priority:
    1. PR body (explicit wallet tag)
    2. .rtc-wallet file in repo root
    3. PR author's GitHub username (fallback)
    4. FALLBACK_WALLET env var
    """
    # 1. PR body
    if PR_BODY:
        w = find_wallet_in_text(PR_BODY)
        if w:
            log(f"[rtc-reward] Wallet found in PR body: {w}")
            return w

    # 2. .rtc-wallet file (only if repo is checked out)
    w = find_wallet_in_file()
    if w:
        log(f"[rtc-reward] Wallet found in .rtc-wallet file: {w}")
        return w

    # 3. PR author username
    if PR_AUTHOR:
        log(f"[rtc-reward] Falling back to PR author username: {PR_AUTHOR}")
        return PR_AUTHOR

    # 4. Explicit fallback
    if FALLBACK_WALLET:
        log(f"[rtc-reward] Using configured fallback wallet: {FALLBACK_WALLET}")
        return FALLBACK_WALLET

    fail("Could not determine recipient wallet. Add `rtc-wallet: <name>` to the PR body or a .rtc-wallet file.")
    return ""  # unreachable


# ─── RustChain API ────────────────────────────────────────────────────────────

def api_get(path: str) -> dict:
    url = f"{NODE_URL}{path}"
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, context=SSL_CTX, timeout=15) as resp:
        return json.loads(resp.read())


def api_post(path: str, payload: dict) -> dict:
    url = f"{NODE_URL}{path}"
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, context=SSL_CTX, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        fail(f"RustChain API error {e.code}: {body}")
    return {}


def check_node_health() -> None:
    try:
        health = api_get("/health")
        if not health.get("ok"):
            fail(f"RustChain node unhealthy: {health}")
        log(f"[rtc-reward] Node healthy: v{health.get('version', '?')}")
    except Exception as e:
        fail(f"Cannot reach RustChain node at {NODE_URL}: {e}")


def get_balance(wallet: str) -> float:
    try:
        data = api_get(f"/balance/{wallet}")
        return float(data.get("balance_rtc", 0))
    except Exception as e:
        log(f"[rtc-reward] Warning: could not check balance for {wallet}: {e}")
        return -1.0


def send_rtc(to_wallet: str, amount: float) -> dict:
    """Send RTC from WALLET_FROM to to_wallet."""
    payload = {
        "from": WALLET_FROM,
        "to": to_wallet,
        "amount_rtc": amount,
        "admin_key": ADMIN_KEY,
        "memo": f"RTC reward for PR #{PR_NUMBER} in {REPO}",
    }
    return api_post("/transfer", payload)


# ─── GitHub comment ───────────────────────────────────────────────────────────

def post_pr_comment(body: str) -> None:
    if not GH_TOKEN or not REPO or not PR_NUMBER:
        log("[rtc-reward] Skipping PR comment (missing token/repo/PR number)")
        return
    api_url = f"https://api.github.com/repos/{REPO}/issues/{PR_NUMBER}/comments"
    payload = {"body": body}
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        api_url, data=data,
        headers={
            "Authorization": f"Bearer {GH_TOKEN}",
            "Content-Type": "application/json",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            log(f"[rtc-reward] Posted comment: {resp.geturl()}")
    except Exception as e:
        log(f"[rtc-reward] Warning: could not post comment: {e}")


# ─── Main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    log("=" * 60)
    log("RTC Reward Action — starting")
    log(f"  Node:        {NODE_URL}")
    log(f"  Amount:      {AMOUNT} RTC")
    log(f"  From wallet: {WALLET_FROM}")
    log(f"  Dry run:     {DRY_RUN}")
    log("=" * 60)

    # Health check
    check_node_health()

    # Discover recipient
    recipient = resolve_wallet()
    log(f"[rtc-reward] Recipient wallet: {recipient}")

    # Check source balance
    src_balance = get_balance(WALLET_FROM)
    if src_balance >= 0:
        log(f"[rtc-reward] Source balance: {src_balance} RTC")
        if src_balance < AMOUNT and not DRY_RUN:
            fail(f"Insufficient balance: {src_balance} RTC < {AMOUNT} RTC required")

    if DRY_RUN:
        log(f"[rtc-reward] DRY RUN — would send {AMOUNT} RTC from {WALLET_FROM} → {recipient}")
        set_output("recipient_wallet", recipient)
        set_output("tx_id", "dry-run")
        set_output("amount_sent", str(AMOUNT))
        post_pr_comment(
            f"🧪 **[Dry Run] RTC Reward Action**\n\n"
            f"Would have sent **{AMOUNT} RTC** to `{recipient}`.\n\n"
            f"*(Remove `dry-run: true` from the workflow to enable real payments.)*"
        )
        log("[rtc-reward] Dry run complete.")
        return

    # Send RTC
    log(f"[rtc-reward] Sending {AMOUNT} RTC from {WALLET_FROM} → {recipient}…")
    result = send_rtc(recipient, AMOUNT)
    tx_id = result.get("tx_id") or result.get("id") or "unknown"
    log(f"[rtc-reward] Transfer complete. TX: {tx_id}")

    set_output("recipient_wallet", recipient)
    set_output("tx_id", tx_id)
    set_output("amount_sent", str(AMOUNT))

    post_pr_comment(
        f"🎉 **RTC Reward Sent!**\n\n"
        f"**{AMOUNT} RTC** has been sent to `{recipient}` for this merged PR.\n\n"
        f"| Field | Value |\n|---|---|\n"
        f"| Recipient | `{recipient}` |\n"
        f"| Amount | {AMOUNT} RTC |\n"
        f"| TX ID | `{tx_id}` |\n"
        f"| Node | [{NODE_URL}]({NODE_URL}/health) |\n\n"
        f"*Powered by [rtc-reward-action](https://github.com/mtstachowiak/rtc-reward-action)*"
    )

    log("[rtc-reward] Done.")


if __name__ == "__main__":
    main()
