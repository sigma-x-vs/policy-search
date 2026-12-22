# policy-search

Ask questions about a folder of company policy PDFs and get the exact document and page, or a clear "not in the policies".
Use it as a web app, on the command line, or as an MCP server that gives an AI assistant access to your policies.

## What I found

**How the documents were split made no measurable difference. How the question was worded made a very large one.**

I wrote 201 questions with known answers, tuned on 73 of them, and measured on the other 128. In the 94 held-out questions
that have one answer passage, keyword search found it in the first three results 77 times when split by page, 75 times by size and 76
times by section. None of the differences is larger than chance.

- **Wording is the real limit.** Questions that use the words of the policy were found 71 to 74 times out of 74. Questions that say
  the same thing in other words were found 2 to 4 times out of 20.
- **Sections cost far less to read.** The first three results hold 147 words by section and 720 by page. If a model reads them,
  that is about a fifth of the text for the same recall. The app therefore uses sections.

<!-- results -->
| Split | Recall@1 | Recall@3 | Recall@5 | MRR | Right page cited first | Recall in first 500 words | Words in top 3 |
|---|---|---|---|---|---|---|---|
| By page | 79.8% (71%-87%) | 81.9% (73%-88%) | 83.0% (74%-89%) | 0.812 | 79.8% (71%-87%) | 80.9% (72%-88%) | 720 |
| By size | 71.3% (61%-79%) | 79.8% (71%-87%) | 81.9% (73%-88%) | 0.759 | 69.1% (59%-78%) | 79.8% (71%-87%) | 426 |
| By section | 76.6% (67%-84%) | 80.9% (72%-88%) | 80.9% (72%-88%) | 0.785 | 77.7% (68%-85%) | 80.9% (72%-88%) | 147 |
<!-- /results -->

Keyword search (BM25), held-out questions, no AI model. Ranges are 95% intervals. A passage counts only if it holds the complete
evidence. All tables are in [reports/results.md](reports/results.md).

**Not yet measured:** search by meaning (embeddings) and answers written by a model. Both are built and tested with scripted
stand-ins, but I have not run them against a real model, so I make no claim about their quality.
[These commands](#measure-it-yourself) measure them.

![The search screen: matching passages on the left, the policy page with highlighted words on the right](docs/screenshot.jpg)

## Quick start

You need Python 3.12 or newer. No AI key is needed to search.

```
pip install -e .
policy-search ask "How long do we have to return goods damaged in transport?"
policy-search serve
```

`serve` prints an access token and opens on http://127.0.0.1:8000. The repository contains 16 invented policies to try it on.

### Use your own policies

```
policy-search --policies path/to/pdfs check
policy-search --policies path/to/pdfs serve
```

`check` shows what was read from each file: number, title, version, starting date, countries, and pages without text. Correct
anything that is wrong, or missing, with a `register.json` in the same folder:

```json
{
  "travel-2025.pdf": {"number": "TRV-01", "title": "Travel", "version": "5", "effective": "2025-01-01", "applies": "Germany, India"}
}
```

Files with the same number are versions of one policy. Only the latest one that has started is searched. Add `--on 2024-05-01` to
`ask` to see what applied on an earlier day.

### Connect an AI assistant (MCP)

Add the server to your assistant's MCP settings. Most of them use this format:

```json
{
  "mcpServers": {
    "policy-search": {
      "command": "policy-search",
      "args": ["--policies", "/full/path/to/pdfs", "mcp"]
    }
  }
}
```

The server is read-only, runs on your machine and needs no key.

| Tool | What it does |
|---|---|
| `search_policies` | Finds passages, for a country and a date if given |
| `read_page` | Returns one full page |
| `list_policies` | Lists the policies in force, with versions |
| `check_quote` | Confirms that a quote is on a page word for word, so the assistant can check itself before it cites |

### Written answers

Set a model from any OpenAI-compatible service, or a local server. [.env.example](.env.example) lists every setting.

```
LLM_MODEL=...  LLM_API_KEY=...  LLM_BASE_URL=...  policy-search serve
```

### Docker

```
docker build -t policy-search .
docker run -p 8000:8000 -e APP_TOKEN=at-least-16-characters -v "$PWD/data/pdf:/policies:ro" policy-search
```

## How it works

```mermaid
flowchart TD
    PDF[Policy PDFs] --> Read[Read text, remember pages, remove headers]
    Read --> Split[Split into sections]
    Q[Question, country, date] --> Filter[Keep only policies in force for that country and day]
    Split --> Filter
    Filter --> BM25[Rank by keyword]
    Filter -.-> Embed[Rank by meaning, optional]
    BM25 --> Fuse[Join the rankings]
    Embed -.-> Fuse
    Fuse --> Show[Passages with page and highlights]
    Fuse --> Agent[Model: search again, read a page, or submit claims with quotes]
    Agent -->|search again| Filter
    Agent --> Check{Code: is every quote in its source?}
    Check -->|yes| Answer[Answer with pages worked out by code]
    Check -->|no, one correction allowed| Agent
    Check -->|still no| Refuse[No confirmed answer]
    Fuse --> MCP[MCP server for AI assistants]
```

| File in `src/policy_search` | Job |
|---|---|
| `corpus.py` | PDFs to text with page positions, versions in force, exact quote lookup |
| `splitters.py` | The three ways to split, behind one interface |
| `keyword.py` | BM25, written out in 60 lines |
| `embeddings.py`, `search.py` | Optional ranking by meaning, filters, rank fusion |
| `agent.py` | The model's tools, the step limit and the checks on its answer |
| `mcp_server.py`, `app.py`, `__main__.py` | The three ways to use it |
| `evaluate.py`, `stats.py` | The measurements |

## Design decisions

- **The model never gives a page number.** It gives a quote. Code finds the quote in the source and works out the page. If one quote
  cannot be found, or a claim contains a number that its quote does not, the model may correct itself once. Then the whole answer is refused.
- **Filters come before ranking.** An outdated version cannot win on keywords because it is never ranked. Without this filter, an
  outdated policy came first for 3 of 94 questions when split by section.
- **The model cannot change the filters.** Country and date come from the user's request, not from the model.
- **All splitters cut the same text.** Each passage is a start and an end in the document, so "does it hold the evidence?" is an exact check.
- **Each splitter got its own best settings** on the development questions, from 180 combinations. The test questions played no part in that.
- **Sections are the default because of the results.** My rule was to take the best development score, which was splitting by page, by
  0.01. After I saw that no difference was measurable, I chose sections because they send less text. This changes no number above.
- **An agent, because of the wording problem.** A model can turn "my boss never replies" into "no decision within five days" and
  search again. Whether that closes the gap is the next thing to measure.
- **Document text is data.** The model is told so, but the protection is in the code: its tools can only read, its quotes are
  checked, and the page shows all text through `textContent`.

## Measure it yourself

```
pip install -c constraints.txt -e ".[dev]"
python tools/evaluate.py                 # the tables above, about 15 seconds, no key
python tools/evaluate.py --tune          # choose the settings again on the development questions
python tools/evaluate.py --embeddings    # adds search by meaning: needs EMBED_MODEL and a key or address
python tools/evaluate.py --answers       # written answers, one search against the agent: needs LLM_MODEL and a key or address
pytest
```

`--answers` asks each of the 128 test questions twice, once with one search and once with the agent, so it makes at least 256 paid
calls. It writes the tokens used next to the scores. Try a small model first.

To measure your own documents, write questions in the format of [data/questions.json](data/questions.json) and add
`--policies`, `--questions` and `--no-layouts`.

## Cost

Search costs nothing per question. On a laptop it answers in under a millisecond and indexes the 43 sample pages in about 15
milliseconds, after half a second to read the PDFs. Written answers cost whatever your model charges. The agent stops after five
steps and one correction.

## Limitations

- **I wrote the policies and the questions.** Many questions use the words of the policies, which makes keyword search look better than it
  would with real employees. The paraphrased questions are probably closer to real use. Measure on your own documents before you rely on it.
- **The collection is small.** With 43 pages and 94 questions, a true difference of up to about 7 points between splitters could stay hidden. A
  collection of thousands of pages may behave differently.
- **"Weak match" is a poor warning.** It caught 12 of 14 unanswerable questions, but also warned on 29 of 94 that had an answer.
  Search alone cannot say reliably that the policies are silent.
- **A real quote can still be misused.** The check proves that the words are on the page and the numbers match. It does not prove
  that the claim follows from them. Read the highlighted passage for anything that matters.
- **The test questions were measured before and after a bug fix.** After the first results, a unit test found that the overlap setting had no effect in PDFs without blank
  lines. I fixed it and tuned again. The chosen settings and the scores did not change.
- **PDFs must contain text.** Scanned pages are reported by `check` but not read. Tables are read row by row, so tables with merged or
  wrapped cells may come out scrambled.
- **Sections need numbered headings** ("4.2 Splitting"). Other documents are split by size.
- **The keyword rules are for English.**
- **One shared access token.** There are no user accounts, and everyone who signs in sees every policy. Request limits are kept in
  memory for each process. Put it behind your own sign-in and HTTPS before you open it to a company.
- **Development only:** Pillow 13.0.0, which comes with reportlab, has an open advisory without a fix (CVE-2026-137940). It is used only to draw
  the sample PDFs and is not installed with the app.

## Sample data

"Brindlemark" and its policies are invented. `python tools/make_policies.py` builds the PDFs from the text in `data/policies`. A fixed
seed decides fonts and margins, so that page breaks fall where nobody chose them, and fills the hotel price table. The results also hold for the same
words in five other layouts: recall@3 stays between 78.7% and 83.0% for all three splitters.

## Licence

[MIT](LICENSE)
