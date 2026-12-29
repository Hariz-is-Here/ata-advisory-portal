# ATA AI Advisory Portal

A small portal for Agensi Teknologi Awam (ATA), a made-up Malaysian public agency. It does two things:

1. Answers questions about official PDF documents in Bahasa Melayu or English. Every answer shows the document, the page and the exact words it came from. If the documents don't have the answer, it says so.
2. Takes a service need in plain words and recommends 3 products from a catalogue of 18, with reasons. If the need is too vague it asks one question first.

There are two roles. An admin (an ATA officer) uploads and deletes documents and reads the query log. A public user asks questions and gets recommendations. An admin can do those too.

**Demo video:** [docs/demo.mp4](docs/demo.mp4), about 3 minutes, with captions. It shows both features and both roles. The waiting times are shortened.


https://github.com/user-attachments/assets/b4dd8b0b-bd38-42f1-b541-b228b553aff5


## Run it

This is the setup with Ollama. It needs no API key and nothing leaves your computer.

**What you need**

| | |
|---|---|
| Programs | [Docker Desktop](https://www.docker.com/products/docker-desktop/), [Ollama](https://ollama.com/download) and Python 3 (for one small script) |
| Model for the answers | `qwen3.5:4b`, a 3.3 GB download |
| Model for the search | `bge-m3`, a 1.2 GB download |
| Minimum | 16 GB RAM. No graphics card needed, but a question then takes about 2 minutes |
| Better | A graphics card with 4 GB (what I used), about 20 to 40 seconds a question. With about 6 GB or more both models should fit on the card, which should be faster. I haven't tested that |
| Disk | about 10 GB for the models and the Docker images |

I built and tested it on Windows 11 with Ollama 0.40, on a laptop with an Intel i5-11400H, 24 GB RAM and an NVIDIA RTX 3050 with 4 GB. Without the graphics card the two models used 5.3 GB of RAM, and Docker about 1 GB more. I only tested on this laptop, so 16 GB is my estimate from those numbers.

**Steps**

1. Get the code and the two models.

   ```
   git clone https://github.com/Hariz-is-Here/ata-advisory-portal.git
   cd ata-advisory-portal
   ollama pull qwen3.5:4b
   ollama pull bge-m3
   ```

2. Make the settings file. It fills in random passwords and never overwrites an existing `.env`. Nothing in it has to be changed for Ollama.

   ```
   python make_env.py
   ```

3. Start it. The first time takes a few minutes.

   ```
   docker compose up --build -d
   ```

4. Open http://127.0.0.1:8601. The admin and public sign-ins are in `.env`. Anyone can also make a public account on the sign-in page.

5. Sign in as admin, open Documents and upload the four PDFs. Wait until each one says `Ready`. All four took about 3 minutes on my laptop. The name you type is the one shown in the citations. These are the names I used, and the question sets in `evaluation/` need them:

   | File | Name to type |
   |---|---|
   | `1974dc043923c87497e040acd0a23d38.pdf` | JDN Garis Panduan Pengadaptasian AI Sektor Awam (BM) |
   | `NATIONAL-GUIDELINES-OF-AIGE-20241118.pdf` | AIGE National Guidelines on AI Governance and Ethics (EN) |
   | `Malaysia-Digital-Economy-Blueprint_ENG.pdf` | MyDIGITAL Malaysia Digital Economy Blueprint (EN) |
   | `Malaysia-Digital-Economy-Blueprint_BM.pdf` | MyDIGITAL Rangka Tindakan Ekonomi Digital Malaysia (BM) |

The first question after a break is slower, because Ollama has to load the model again.

To stop it, run `docker compose down`. Your data stays. Add `-v` to delete the data too.

**If something doesn't work**

- *A document says "failed", or a question gives an error.* Sign in as admin and do it again. An admin sees the reason, for example that a model isn't downloaded yet or that Ollama isn't running. Then press "Index again" on the document.
- *Linux: the portal can't reach Ollama.* Ollama only listens to the computer itself by default, and Docker on Linux counts as another one. Start Ollama with `OLLAMA_HOST=0.0.0.0 ollama serve`, and keep port 11434 closed in the firewall. I haven't tested this on Linux.

**A cloud model instead of Ollama (optional)**

This is faster and needs less memory, but the question and the passages that were found are sent to the provider. Put these in `.env` and run `docker compose up -d` again. The search still uses `bge-m3` in Ollama, so the documents don't need to be indexed again.

```
OPENAI_API_KEY=your Gemini key
OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
OPENAI_MODEL=gemini-3.5-flash-lite
LOCAL_SEARCH=yes
```

The settings start with `OPENAI_` because Gemini accepts calls from the OpenAI client. With an OpenAI key, only fill in `OPENAI_API_KEY`, then press "Index again" on each document. I could not test OpenAI, because my account had no credit. With Gemini, an earlier version got 47 of the 48 document questions I had then. I haven't repeated that with the final version.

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
    G --> M[Ollama, or a cloud model]
    Q --> M
    R --> M
    A --> D
```

**Documents.** A PDF is read page by page and cut into pieces that never cross a page, so a piece always has one page number. A question is searched by meaning in each language and by keyword, where a rare word counts more than a common one, and the result lists are merged. Searching by meaning is what lets an English question find a page written in BM. The search uses small pieces, but the model gets the whole page they came from, so a list is never cut in half. It gets the best 6 pages, or 10 with a cloud model.

**Citations.** Each source shows the PDF page number, and the printed page number too when it's different. The model has to copy a quote for each source. Code then looks for that quote in the pages the model was given. The page number comes from where the quote really is, not from what the model says. A quote that isn't there is thrown away. If no quote is left after a second try, the portal says it could not find the answer.

**Recommendations.** The model turns the need into facts such as task, indoor or outdoor, lift, carrying, load, budget and deadline. Code compares those facts with the catalogue. The model then ranks the products and writes the reasons. Code has the last word: a product with a problem is always marked as a weak match, unknown products are dropped, and a reason is replaced if it has a number that isn't in the catalogue or the need, or says something wrong about lifts. For a product with a problem, the reason comes from the catalogue and the problem from code, so the model can't claim that it fits. A language only counts if the visitor mentions one. The portal only asks a question back when the model couldn't work out what the job is. If the price range can go above the budget, code adds a note.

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

Python 3.13, FastAPI, Streamlit, PostgreSQL 17 with pgvector, LangGraph, pypdfium2 and Docker Compose. Models: `qwen3.5:4b` for the answers and `bge-m3` for search, both in Ollama. The answers can also come from `gemini-3.5-flash-lite` or `gpt-6-luna`. An AI coding assistant (Claude Code) helped write the code.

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

Measured on 28 and 29 December 2026 with Ollama, `qwen3.5:4b` and `bge-m3`, on the laptop described above. Each question goes through the guardrail, the search, the answer and the citation check, the same way as in the portal.

| Check | Score |
|---|---|
| Set 1, document questions used while building | 18 of 20 |
| Set 2, written later | 18 of 18 |
| Set 3, written last | 13 of 14 |
| Refusals and allowed requests | 20 of 20 |
| Service needs | 22 of 22 |

A document question only counts as right if the fact, the document, the page and the language are all right. 14 of the 52 questions have no answer in the documents, and the portal didn't make one up for any of them. A service need counts if the right product comes first and isn't marked as a weak match, or if a vague need gets a question back.

The three misses:

- Q13, about security by design: it found the right page but described the next point on that page.
- L07, which computer beat Garry Kasparov: the JDN document does mention it, but the model didn't find it there, so the portal refused the question as off topic.
- Q03, how many thrusts the blueprint has: the answer was right, but it also cited page 41, which I hadn't listed as a correct page. That page does say "6 THRUSTS", so I added it to the question file afterwards and left the score as it was.

Please read the scores with some care. My first full run with Ollama got 84 of 90. I looked at every miss, fixed what I could in the search, the prompts and the checks, and ran everything again. The service needs took a few more rounds of fixing and testing before all 22 were right. So none of the sets is completely new to the portal, and your own questions will probably score a bit lower.

On this laptop a document question usually takes about 25 seconds, and up to a minute. A recommendation takes about 35 seconds.

## Known limitations

- Scanned pages can't be read. The Documents page says how many pages of a file have no text.
- The citation check proves the quote is on the page. It can't prove that the model understood it correctly, so read the quote.
- The same question can get a slightly different answer on another day. If the English and BM editions say the same thing, the source is sometimes the edition in the other language.
- Each question stands alone. The portal doesn't remember the one before.
- Hiding personal data works for IC numbers, phone numbers and emails, not for names or addresses.
- A refresh of the browser signs you out.
- With Gemini's free tier I got 15 calls a minute, which is about 7 questions a minute for the whole portal. After that people see a "try again" message. Google may also use what you send to improve its products, so use it only with public documents.
- `data/catalogue.csv` is typed from the table in the brief. The page numbers are for the four PDFs in the email from Robopreneur.
- `qwen3.5:4b` is a small model. It can say "not found" when the answer is there, or miss a detail. The same question can also give another answer on other hardware.
- It answers one question at a time, so with several people at once they have to wait.
- Ollama itself crashed a few times on my 4 GB card. The portal tries again. If that fails too, a question gets a "try again" message and a document gets an "Index again" button.
- Tables lose their layout when a PDF is turned into text, so a question about a complicated table can go wrong.

## Security

See [SECURITY_NOTE.md](SECURITY_NOTE.md) for the one-page note, or the same text as a [PDF](SECURITY_NOTE.pdf).
