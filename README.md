# AI Blog Platform

Researches a topic, writes a sourced blog, adapts it for up to eight external platforms and tracks what you
publish and which backlinks are live. It prepares content only: **you publish everything yourself**, and nothing
connects to your website, CMS or any platform account.

## How it works

```
topic > research > validate > write > SEO > fact check > quality check > reader questions > YOUR APPROVAL
      > adapt for chosen platforms > backlinks > image prompts > YOUR FINAL REVIEW > package
```

The workflow runs in LangGraph and saves a checkpoint after each step, so it survives restarts, waits for approval
as long as needed, and retries from the step that failed.

| Part | Technology |
| --- | --- |
| `frontend/` | React, TypeScript, Vite, Tailwind, shadcn/ui, TanStack Query |
| `backend/app/api` | FastAPI routes under `/api/v1` |
| `backend/app/graph`, `agents`, `prompts` | LangGraph workflow, eight agents and their prompts |
| `backend/app/services` | Research, SEO, platforms, backlinks, images, exports, LLM providers |
| `backend/app/workers` | Celery jobs |
| Data | PostgreSQL (content and checkpoints), Redis (queue, cache, rate limits) |

## Run locally without Docker

Needs Python 3.12+ and Node 22.12+. An embedded PostgreSQL is downloaded with the Python packages; Redis is not needed.

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Linux or macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env          # Linux or macOS: cp. GEMINI_API_KEY can also be added later in the app
python scripts/dev.py
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. **The first account you create becomes the administrator**, then sign-up closes.
API documentation is at http://localhost:8000/api/docs.

## Deploy on Ubuntu with Docker

1. Install Docker Engine with the Compose plugin.
2. Copy `backend/.env.example` to `backend/.env`. Set `JWT_SECRET` and `POSTGRES_PASSWORD`. AI keys can go here or in **AI Settings**.
3. Start it:

   ```bash
   docker compose --env-file backend/.env up -d --build
   ```

4. The app listens on `127.0.0.1:8080` only. Put HTTPS in front of it, for example with Nginx and Certbot on the host:

   ```nginx
   server {
       server_name blog.example.com;
       client_max_body_size 12m;
       location / {
           proxy_pass http://127.0.0.1:8080;
           proxy_set_header Host $host;
           proxy_set_header X-Forwarded-For $remote_addr;
           proxy_read_timeout 300s;
       }
   }
   ```

5. Open the site **straight away** and create the first account, because it becomes the administrator.

Sign-in needs HTTPS (or `localhost`), because the session cookie is marked secure.

Useful commands:

```bash
docker compose --env-file backend/.env logs -f api worker
docker compose --env-file backend/.env exec -T postgres pg_dump -U blog blog > backup.sql   # also back up the "storage" volume
```

Updating is the same `up -d --build` command. Migrations run before the API starts.

## Keeping costs down

- Research is cached (7 days by default, 1 day at most when facts are time-sensitive). Identical AI requests reuse the saved answer.
- SEO scoring, the quality check, similarity checks, link checks and claim detection are rule-based and use no tokens.
- You can regenerate a single section, field or platform. A fact check only covers sentences that changed.
- Your website version reuses the original article. Each external platform costs one request, so pick only those that fit.
- Daily request and token limits stop further calls. Set them in **AI Settings**.

**AI Usage & Costs** shows token counts reported by the provider and estimates at list price. It never guesses missing
numbers. Your provider's billing page is the authority.

### Providers

Gemini is the primary provider. Its Flash models have a rate-limited free tier
([pricing](https://aistudio.google.com/docs/pricing)), and Google may use free-tier content to improve its products.
Grok is an optional fallback and is **off by default**, because xAI's [pricing](https://docs.grok.com/docs/pricing)
lists no free API tier. OpenAI GPT is also built in and is billed to your OpenAI account
([pricing](https://developers.openai.com/api/docs/pricing)).

In **AI Settings** an administrator can, without a restart:

- add or replace the API key of a provider and test it,
- change model names, and choose the primary and fallback provider,
- add any other service with an OpenAI-compatible Chat Completions API, such as OpenRouter, DeepSeek, Groq, Mistral or a
  local Ollama server. From Docker, reach a server on the host at `http://host.docker.internal:PORT`.

When a model is busy or out of quota, the provider's other model steps in, then the fallback provider if it is on. The
workflow log and the article show which model wrote the draft.

Keys saved in the app are encrypted with a key derived from `JWT_SECRET`, are never sent to the browser, and win over keys
in `backend/.env`. If you change `JWT_SECRET`, enter them again. Cost estimates exist only for models with a known list price.

### Quality check

Before your approval, every article is compared with the passages saved from its sources:

- **Figures:** amounts, percentages, dates and larger numbers must appear in a source.
- **Wording:** ten or more words in a row that match a source or one of your approved articles are flagged.

If something is flagged, the AI edits only those passages, for up to two rounds (**AI Settings > Automatic quality fixes**).
Edits that do not reduce the problems are undone. The rest is listed in the **Quality** tab, where **Fix with AI** runs
another round. After your first decision the workflow never makes these edits by itself.

The tab also shows:

- **Faithfulness:** the share of checked claims that the research supports, taken from the fact check at no extra cost.
- **Reader questions:** which of the topic's questions the article answers, and whether the research has facts for the
  rest. This costs one AI request per version of the text. An answer counts only if its quote is found in the article.

### Better research

Without extra keys, sources come from GDELT and Hacker News, which is thin for many niches and can be slow. Research that
finds too little evidence stops and says so instead of inventing facts. For better results:

1. Set `TAVILY_API_KEY` for web search. This makes the biggest difference, so set it on servers too.
2. Paste trusted source URLs when you start a blog, or
3. set `HTTP_CONTACT` to enable Wikipedia.

## Limits to know about

- Facts must include a quote found in the source page. That proves where a claim came from, not that the source is right.
- The quality check sees only the saved passages, not whole pages, and matches numbers without judging what they describe.
  Check prices and dates at the source before you publish.
- Link checks read the page's HTML. Pages that need a login or JavaScript are reported as inaccessible; record those by hand.
- A detected link does not mean a search engine indexed it. `nofollow`, `ugc` and `sponsored` are reported only when seen.
- Platform rules in the app are guidance. Check each platform's current policy, especially on AI-written content.

## Tests

```bash
cd backend && ruff check . && pytest      # real PostgreSQL, scripted AI provider, no network
cd frontend && npm run build && npm run lint
```
