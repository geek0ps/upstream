# Upstream

A weekly, plain-English digest of releases for the tools DevOps and platform
teams depend on. A static Hugo site with an email newsletter through
[Buttondown](https://buttondown.com).

## How it works

```text
Monday 06:00 UTC   GitHub Action collects the week's releases (data/tools.yaml)
                   An LLM drafts a headline, a few bullets and an action per tool
                   A pull request opens with the draft post
You                Review and edit the PR, then merge
On merge           The site deploys to GitHub Pages
                   A draft email is created in Buttondown
You                Check the draft in Buttondown and press Send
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
2. Copy your API key from https://buttondown.com/requests and add it to the
   repo as the secret `BUTTONDOWN_API_KEY`.
3. That's it. When a new issue is merged, the **Email draft** workflow turns it
   into an email and saves it in Buttondown as a draft. Nothing is sent until
   you press Send.

To preview the email for any post without the API, write it to a file and open it in a browser:

```bash
.venv/bin/python scripts/email_draft.py content/posts/<date>.md --html preview.html
```

If your site has a custom domain, set the repository variable `SITE_URL` so
the "Read it on the web" link points to it.

Buttondown can also email new posts straight from the RSS feed
(`/posts/index.xml`), but that's a paid add-on. The draft workflow does the
same job on the free plan.

## Adding a tool

Add an entry to `data/tools.yaml` with an `id`, `name`, `repo` and `category`.
Any project that publishes GitHub Releases works. If the repo also publishes
Helm chart or sub-module releases, add a `tags` regex so only the main
product's releases are included (for example `'^v\d'`).
