# Model providers and matched evaluation

The default OpenAI-compatible path (including local Ollama) is unchanged. The
native Anthropic adapter translates tool schemas, tool-use IDs, parallel results,
system messages and usage, retaining provider-native content for checkpoints.
The graph remains the only executor: no server-side tools or direct shell access
are granted to the model. Configure only on a fresh run; do not switch provider
or model while work is queued or waiting for approval.

## Anthropic Messages API (explicit API-key access)

In the repository-root .env, set:
```dotenv
REPOPILOT_LLM_PROVIDER=anthropic
REPOPILOT_LLM_MODEL=<exact Claude model ID>
REPOPILOT_ANTHROPIC_API_KEY=<your authorized API key>
```
Set the existing per-million-token input/output rates for cost estimates.
Input totals include cache read/write tokens; reply events distinguish them.
The existing estimated cost uses the configured flat input rate, not a billing
statement. Keep embeddings on their separate OpenAI-compatible endpoint if
using the optional code index; do not supply an Anthropic key to that endpoint.
Hosted inference sends issue and relevant code/tool results to the provider;
only use repositories you are authorized to share.

## Experimental Claude Code CLI (local supervised evaluation only)

No API-key bridge. Install and sign into the current official CLI yourself,
using an account authorized for the workload. Run from the host, not Docker.
Use an isolated OS account/workspace with no sensitive files and no managed
hooks/plugins capable of running commands. The adapter launches a fresh
restricted CLI process in a temporary directory, disables built-in and MCP
tools, passes the conversation on stdin, requests one structured proposal and
disables session persistence. The graph executes any proposals under its
ordinary permissions. Unsupported CLI versions/flags fail rather than relaxing
constraints. Managed configuration is outside the adapter's control.
```dotenv
REPOPILOT_LLM_PROVIDER=claude_code
REPOPILOT_LLM_MODEL=sonnet
```
This is not native tool calling: it uses structured JSON proposals, and CLI
output budgets/overhead differ from the native API. Treat it as a separate arm,
not as a transparent substitute. No automatic provider fallback, no credential
extraction, and no unattended service deployment. Verify CLI availability, login
and flags before any live call.

## Benchmark plan (manual; no calls on CI)

1. Keep old results unchanged. On this branch rerun a small *dev* subset using
   Qwen with the existing fixed budgets, then Claude API/CLI on identical tasks.
2. Record exact model, provider, commit, endpoint, task hash and budget. Use new,
   unique evaluation names. Stop if any safety gate fails, or on unexpected
   endpoint/auth/usage-limit errors. Inspect tool failures and latency before
   spending further credits.
3. Freeze the selected configuration before evaluating the existing frozen test
   split; do not use test answers to tune. It's a small historical benchmark,
   not a new blind holdout.
4. Run from services/agent-svc after the stack/images have been initialized:
```bash
# Sample commands: each launches inference only when explicitly run.
REPOPILOT_LLM_PROVIDER=openai_compatible uv run repopilot eval run --name qwen-dev-new --split dev --task orders-api-005
REPOPILOT_LLM_PROVIDER=claude_code uv run repopilot eval run --name claude-code-dev-new --split dev --task orders-api-005 --model sonnet
```
For native Anthropic, use provider anthropic, a configured API key, and an exact
Claude model ID. Use the same max-seconds and code-index settings in each arm.
5. Compare from repo root after matched reports are complete:
```bash
python scripts/compare_providers.py eval/reports/qwen-dev-new.jsonl eval/reports/claude-code-dev-new.jsonl
```
The comparison rejects mismatched tasks, split, task hash, budget or git SHA.
It reports resolution, infrastructure errors, heuristic failure families,
tool failures, tokens, median latency, cost estimate and safety counters.
Do not interpret tool-call failures as a standalone malformed-call rate.
