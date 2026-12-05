# Upstream

A weekly, plain-English digest of releases for the tools DevOps and platform
teams depend on. A static Hugo site with an email newsletter through
[Buttondown](https://buttondown.com).

## How it works

```text
Monday 06:00 UTC   GitHub Action collects the week's releases (data/tools.yaml)
                   An LLM drafts one summary per tool (all its releases that week)
                   A pull request opens with the draft post
You                Review and edit the PR, then merge
On merge           The site deploys to GitHub Pages
                   Buttondown sees the new item in the RSS feed and emails it
```

## Run it locally

You need Python 3.10+ and Hugo.

```bash
python3 -m venv .venv && .venv/bin/pip install -r scripts/requirements.txt
```

Draft a post without calling an LLM (good for testing):

```bash
.venv/bin/python scripts/digest.py --days 7 --no-llm
```

Draft it for real with the Anthropic API:

```bash
ANTHROPIC_API_KEY=... .venv/bin/python scripts/digest.py --days 7
```

Or with AWS Bedrock, using your normal AWS credentials:

```bash
LLM_PROVIDER=bedrock AWS_REGION=us-east-1 .venv/bin/python scripts/digest.py --days 7
```

Preview the site:

```bash
hugo server
```

`--days` looks back a fixed number of days and doesn't touch `data/state.json`.
Without it, the script picks up where the last issue stopped.

## Choosing the LLM

| Variable | Values | Default |
|---|---|---|
| `LLM_PROVIDER` | `anthropic`, `bedrock` | `anthropic` |
| `LLM_MODEL` | any model id the provider serves | `claude-opus-5-5` / `anthropic.claude-opus-5-5` |
| `AWS_REGION` | Bedrock region | required for Bedrock |

A week is usually 10 to 20 releases, so either provider costs very little.
For Bedrock, enable model access for the model in your account and region
first.

## Set up on GitHub

1. Push this repo to GitHub.
2. **Settings → Pages**: set Source to **GitHub Actions**.
3. **Settings → Actions → General**: enable **Allow GitHub Actions to create
   and approve pull requests**.
4. LLM access, one of:
   - **Anthropic API**: add the secret `ANTHROPIC_API_KEY`.
   - **Bedrock**: add the repository variables `LLM_PROVIDER=bedrock`,
     `AWS_REGION`, and `AWS_ROLE_ARN` (an IAM role that trusts GitHub's OIDC
     provider for this repo and allows `bedrock:InvokeModel`).
5. Optional: set `LLM_MODEL` as a repository variable.
6. Run **Actions → Weekly digest → Run workflow** once to test it.

## Set up the newsletter

1. Create a Buttondown account and put your username in `hugo.toml` under
   `params.buttondown`. The signup form appears on the site.
2. In Buttondown, add an RSS automation pointing at
   `https://<your-site>/posts/index.xml`. The feed carries each issue's full
   content, so the email matches the post.

## Adding a tool

Add an entry to `data/tools.yaml` with an `id`, `name`, `repo` and `category`.
Any project that publishes GitHub Releases works. If the repo also publishes
Helm chart or sub-module releases, add a `tags` regex so only the main
product's releases are included (for example `'^v\d'`).
