# rtc-reward-action

> Automatically award **RustChain (RTC)** tokens when a pull request is merged.

[![GitHub Marketplace](https://img.shields.io/badge/Marketplace-RTC%20Reward%20Action-blue?logo=github)](https://github.com/marketplace/actions/rtc-reward-action)
[![RTC](https://img.shields.io/badge/Powered%20by-RustChain-gold)](https://github.com/Scottcjn/RustChain)

Turn any GitHub repository into a bounty platform. Add one YAML file and your contributors earn crypto for every merged PR — zero extra infrastructure required.

---

## Quick Start

```yaml
# .github/workflows/rtc-reward.yml
on:
  pull_request:
    types: [closed]

jobs:
  reward:
    if: github.event.pull_request.merged == true
    runs-on: ubuntu-latest
    steps:
      - uses: mtstachowiak/rtc-reward-action@v1
        with:
          node-url: https://50.28.86.131
          amount: 5
          wallet-from: project-fund
          admin-key: ${{ secrets.RTC_ADMIN_KEY }}
```

That's it. When a PR merges, the action automatically:

1. Discovers the contributor's RTC wallet (from PR body or `.rtc-wallet` file)
2. Verifies the source wallet has sufficient balance
3. Sends the RTC transfer via the RustChain node
4. Posts a confirmation comment on the PR

---

## Inputs

| Input | Required | Default | Description |
|-------|----------|---------|-------------|
| `node-url` | No | `https://50.28.86.131` | RustChain node URL |
| `amount` | No | `5` | RTC to award per merged PR |
| `wallet-from` | **Yes** | — | Source wallet name |
| `admin-key` | **Yes** | — | Admin key for source wallet (use a secret!) |
| `dry-run` | No | `false` | Simulate without sending |
| `fallback-wallet` | No | PR author's GitHub username | Wallet if none found in PR |

## Outputs

| Output | Description |
|--------|-------------|
| `recipient-wallet` | Wallet that received RTC |
| `tx-id` | RustChain transaction ID |
| `amount-sent` | Amount of RTC sent |

---

## Wallet Discovery

The action finds the recipient wallet in this order:

1. **PR body** — add `rtc-wallet: yourname` anywhere in the PR description
2. **`.rtc-wallet` file** — place a file at the repo root containing your wallet name
3. **PR author's GitHub username** — used as fallback automatically
4. **`fallback-wallet` input** — explicit fallback wallet

### Example PR body

```markdown
Fixes #42 — refactor the scheduler

rtc-wallet: alice_dev
```

---

## Advanced Usage

### Variable rewards by PR size

```yaml
- uses: mtstachowiak/rtc-reward-action@v1
  with:
    wallet-from: project-fund
    admin-key: ${{ secrets.RTC_ADMIN_KEY }}
    amount: ${{ github.event.pull_request.additions > 100 && '10' || '5' }}
```

### Dry-run mode for testing

```yaml
- uses: mtstachowiak/rtc-reward-action@v1
  with:
    wallet-from: project-fund
    admin-key: ${{ secrets.RTC_ADMIN_KEY }}
    dry-run: true
```

### Use outputs in subsequent steps

```yaml
- id: rtc
  uses: mtstachowiak/rtc-reward-action@v1
  with:
    wallet-from: project-fund
    admin-key: ${{ secrets.RTC_ADMIN_KEY }}
- run: echo "Sent ${{ steps.rtc.outputs.amount-sent }} RTC to ${{ steps.rtc.outputs.recipient-wallet }}"
```

---

## RustChain Node API

The action communicates with the RustChain node at `https://50.28.86.131`. Endpoints used:

| Endpoint | Purpose |
|----------|---------|
| `GET /health` | Verify node is alive |
| `GET /balance/{wallet}` | Check source wallet balance |
| `POST /transfer` | Send RTC tokens |

---

## License

MIT — [TestAutomaton](https://github.com/mtstachowiak)
