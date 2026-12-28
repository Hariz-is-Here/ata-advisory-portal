# ATA AI Advisory Portal

A small portal for Agensi Teknologi Awam (ATA), a made-up Malaysian public agency. It does two things:

1. Answers questions about official PDF documents in Bahasa Melayu or English. Every answer shows the document, the page and the exact words it came from. If the documents don't have the answer, it says so.
2. Takes a service need in plain words and recommends 3 products from a catalogue of 18, with reasons. If the need is too vague it asks one question first.

There are two roles. An admin uploads and deletes documents and reads the query log. A public user asks questions and gets recommendations. An admin can do those too.

**Demo video:** [docs/demo.mp4](docs/demo.mp4), about 3 minutes, with captions. It shows both features and both roles. The waiting times are shortened.

## Run it

You need Docker, and Python 3 for one small script. Then pick one of the three AI options.

1. Make the settings file. It fills in random passwords and never overwrites an existing `.env`.

   ```
   python make_env.py
   ```

2. Choose the AI.

   **Gemini for the answers, search on your computer.** This is what I used for the results below and the demo video. The free tier is enough. Install [Ollama](https://ollama.com), run `ollama pull bge-m3`, and set these in `.env`:

   ```
   OPENAI_API_KEY=your Gemini key
   OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
   OPENAI_MODEL=gemini-3.5-flash-lite
   LOCAL_SEARCH=yes
   ```

   The settings start with `OPENAI_` because Gemini accepts calls from the OpenAI client.

   **OpenAI for everything.** Only put your key after `OPENAI_API_KEY=` in `.env`. No Ollama needed. I could not test this one, because my OpenAI account had no credit.

   **Ollama for everything (no key, nothing leaves your computer).** Leave the key empty, install Ollama and get the two models:

   ```
   ollama pull qwen3.5:4b
   ollama pull bge-m3
   ```

3. Start it.

   ```
   docker compose up --build -d
   ```

4. Open http://127.0.0.1:8601. The admin and public sign-ins are in `.env`. Anyone can also make a public account on the sign-in page.

5. Sign in as admin, open Documents and upload the PDFs. Wait until each one says `Ready`.

To stop it, run `docker compose down`. Your data stays. Add `-v` to delete the data too.

After changing `.env`, run `docker compose up -d` again. If the search model changed too, press "Index again" on each document, because every search model makes its own kind of numbers.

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
    G --> M[Gemini, OpenAI or Ollama]
    Q --> M
    R --> M
    A --> D
```

**Documents.** A PDF is read page by page and cut into pieces that never cross a page, so a piece always has one page number. A question is searched by meaning in each language and by keyword, and the result lists are merged. Searching by meaning is what lets an English question find a page written in BM. The best 20 pieces go to a cloud model, or 8 to the small local one.

**Citations.** The model has to copy a quote for each source. Code then looks for that quote in the pieces that were found. The page number comes from where the quote really is, not from what the model says. A quote that isn't there is thrown away. If no quote is left after a second try, the portal says it could not find the answer.

**Recommendations.** The model turns the need into facts such as task, indoor or outdoor, lift, load, budget and deadline. Code compares those facts with the catalogue. The model then ranks the products and writes the reasons. Code has the last word: a product with a problem is always marked as a weak match, unknown products are dropped, and a reason with a number that isn't in the catalogue or the need is replaced. For a product with a problem, the reason comes from the catalogue and the problem from code, so the model can't claim that it fits. If the price range can go above the budget, code adds a note.

**Guardrails.** IC numbers, phone numbers and emails are hidden before the text reaches the model or the log. Unsafe and personal data requests are refused right away. A question that looks off topic is still searched first, and only refused if the documents have no answer, because the guardrail can't know what every document says. Refusals are polite and in the language of the request. If the text is too short to tell the language, the language chosen on the screen is used. Text inside documents is treated as content, not as instructions.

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
| `data/` | The catalogue, and its use cases in BM |
| `evaluation/` | Questions with known answers for checking the real model |

## Tools

Python 3.13, FastAPI, Streamlit, PostgreSQL 17 with pgvector, LangGraph, pypdfium2 and Docker Compose. Models: `gemini-3.5-flash-lite` for the answers and `bge-m3` for search. The other options are `gpt-6-luna` with `text-embedding-3-small`, or `qwen3.5:4b` with `bge-m3`. An AI coding assistant (Claude Code) helped write the code.

## Tests

The tests use a stand-in for the model, so they are free and quick. They need the database from Docker Compose and use their own test database.

```
pip install -r requirements.txt pytest
docker compose up -d db
python -m pytest
```

These ask the real model and print every answer, right or wrong. The last three need the documents to be uploaded first, with names that start with `JDN`, `AIGE` and `MyDIGITAL`:

```
python evaluation/check_model.py
python evaluation/check_answers.py
python evaluation/check_answers.py new
python evaluation/check_answers.py last
```

## Results

Measured on 28 December 2026 with the final version, `gemini-3.5-flash-lite` and `bge-m3`. Each question goes through the guardrail, the search, the answer and the citation check, the same way as in the portal.

| Check | Score |
|---|---|
| Set 1, document questions used while building | 18 of 18 |
| Set 2, written later | 18 of 18 |
| Set 3, written last | 11 of 12 |
| Refusals and allowed requests, first and new set | 20 of 20 |
| Service needs, first and new set | 20 of 20 |

A document question only counts as right if the fact, the document, the page and the language are all right. 14 of the 48 questions have no answer in the documents, and the portal didn't make one up for any of them.

Please read the scores with some care. I used set 1 to fix the prompts and the search. Set 2 also led to one fix: the guardrail had refused two questions that the documents do answer. Set 3 was written after that. The miss there (L07, which computer beat Garry Kasparov) was answered correctly in an earlier run and not found in the last one, so the same question doesn't always give the same result.

One of the 40 refusal and need checks hit Gemini's limit per minute and passed when I ran it again. An answer usually takes 2 to 8 seconds. With `qwen3.5:4b` instead of Gemini, an earlier version got 15 of 18 on set 1.

## Known limitations

- Scanned pages can't be read. The Documents page says how many pages of a file have no text.
- The citation check proves the quote is on the page. It can't prove that the model understood it correctly, so read the quote.
- The same question can get a slightly different answer on another day. If the English and BM editions say the same thing, the source is sometimes the edition in the other language.
- Each question stands alone. The portal doesn't remember the one before.
- Hiding personal data works for IC numbers, phone numbers and emails, not for names or addresses.
- A refresh of the browser signs you out.
- The free Gemini tier allowed 15 calls a minute when I tested it, which is about 7 questions a minute for the whole portal. After that people see a "try again" message. Also, Google may use what you send to improve its products. Use it only with public documents.
- The brief says the PDFs and catalogue.csv were attached to the email, but my email only had the brief. I downloaded the PDFs from the links in the brief and typed the catalogue from its table. If your copies are different, the page numbers may differ too.
- The local model is slow on a small graphics card and makes more mistakes than the cloud model. Ollama itself crashed a few times on a 4 GB card during testing, both when answering and when indexing. The portal tries again. If that fails too, a question gets a "try again" message and a document gets an "Index again" button.

## Security

See [SECURITY_NOTE.md](SECURITY_NOTE.md) for the one-page note, or the same text as a [PDF](SECURITY_NOTE.pdf).
