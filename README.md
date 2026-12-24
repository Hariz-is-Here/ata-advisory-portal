# ATA AI Advisory Portal

A small portal for Agensi Teknologi Awam (ATA), a made-up Malaysian public agency. It does two things:

1. Answers questions about official PDF documents in Bahasa Melayu or English. Every answer shows the document, the page and the exact words it came from. If the documents don't have the answer, it says so.
2. Takes a service need in plain words and recommends 3 products from a catalogue of 18, with reasons. If the need is too vague it asks one question first.

There are two roles. An admin uploads and deletes documents and reads the query log. A public user asks questions and gets recommendations. An admin can do those too.

## Run it

You need Docker, and Python 3 for one small script. Then pick one of the two AI options.

1. Make the settings file. It fills in random passwords and never overwrites an existing `.env`.

   ```
   python make_env.py
   ```

2. Choose the AI.

   **OpenAI:** put your key after `OPENAI_API_KEY=` in `.env`.

   **Ollama (free, runs on your computer):** leave the key empty, install Ollama and get the two models:

   ```
   ollama pull qwen3.5:4b
   ollama pull bge-m3
   ```

3. Start it.

   ```
   docker compose up --build -d
   ```

4. Open http://127.0.0.1:8601. The admin and public sign-ins are in `.env`. Anyone can also make a public account on the sign-in page.

5. Sign in as admin, open Documents and upload the PDFs. Wait until each one says `ready`.

To stop it, run `docker compose down`. Your data stays. Add `-v` to delete the data too.

If you change from OpenAI to Ollama or back, run `docker compose up -d` again and press "Index again" on each document, because the two make different kinds of search numbers.

## How it works

```mermaid
flowchart LR
    U[Browser] --> S[Streamlit screens]
    S --> A[FastAPI]
    A --> G[Guardrails]
    G --> Q[Document Q&A]
    G --> R[Recommender in LangGraph]
    Q --> D[(PostgreSQL with pgvector)]
    R --> C[catalogue.csv]
    G --> M[OpenAI or Ollama]
    Q --> M
    R --> M
    A --> D
```

**Documents.** A PDF is read page by page and cut into pieces that never cross a page, so a piece always has one page number. A question is searched by meaning and by keyword, and the two result lists are merged. Searching by meaning is what lets an English question find a page written in BM.

**Citations.** The model has to copy a quote for each source. Code then looks for that quote in the pieces that were found. The page number comes from where the quote really is, not from what the model says. A quote that isn't there is thrown away. If no quote is left after a second try, the portal says it could not find the answer.

**Recommendations.** The model turns the need into facts such as task, indoor or outdoor, lift, load, budget and deadline. Code compares those facts with the catalogue. The model then ranks the products and writes the reasons. Code has the last word: a product with a problem is always marked as a weak match, unknown products are dropped, and a reason with a number that isn't in the catalogue or the need is replaced. For a product with a problem, the reason comes from the catalogue and the problem from code, so the model can't claim that it fits.

**Guardrails.** IC numbers, phone numbers and emails are hidden before the text reaches the model or the log. Off topic, unsafe and personal data requests get a polite refusal in the language of the request. Text inside documents is treated as content, not as instructions.

**Roles.** They are checked in the API on every request. The screens only hide what a user can't use.

| File | What it does |
|---|---|
| `portal/api.py` | Routes and role checks |
| `portal/service.py` | One question from start to log |
| `portal/documents.py` | Reading PDFs, indexing and search |
| `portal/answers.py` | Answers and the citation check |
| `portal/recommender.py` | Catalogue, checks and the LangGraph flow |
| `portal/guard.py` | Masking and refusals |
| `portal/auth.py` | Passwords, sign-in and sessions |
| `prompts/` | What the model is told |
| `ui/` | Streamlit screens |

## Tools

Python 3.13, FastAPI, Streamlit, PostgreSQL 17 with pgvector, LangGraph, pypdfium2 and Docker Compose. Models: `gpt-6-luna` with `text-embedding-3-small`, or `qwen3.5:4b` with `bge-m3`. An AI coding assistant (Claude Code) helped write the code.

## Tests

The tests use a stand-in for the model, so they are free and quick. They need the database from Docker Compose and use their own test database.

```
pip install -r requirements.txt pytest
docker compose up -d db
python -m pytest
```

These ask the real model and print every answer, right or wrong. The second one needs the documents to be uploaded first:

```
python evaluation/check_model.py
python evaluation/check_answers.py
```

## Known limitations

- Scanned pages can't be read. The Documents page says how many pages of a file have no text.
- The citation check proves the quote is on the page. It can't prove that the model understood it correctly, so read the quote.
- Each question stands alone. The portal doesn't remember the one before.
- Hiding personal data works for IC numbers, phone numbers and emails, not for names or addresses.
- A refresh of the browser signs you out.
- The local model is slow on a small graphics card and makes more mistakes than the cloud model. Ollama itself crashed a few times on a 4 GB card during testing. The portal tries again, and shows a "try again" message if that fails too.
