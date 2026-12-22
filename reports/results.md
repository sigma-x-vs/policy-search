# Results

Written by `python tools/evaluate.py`. Do not edit by hand.

Keyword search (BM25), no model. 16 documents, 43 pages. Held-out test questions: 94 with one passage, 20 that need two, 14 without an answer. Ranges are 95% intervals.

## Which split finds the right passage?

| Split | Recall@1 | Recall@3 | Recall@5 | MRR | Right page cited first | Recall in first 500 words | Words in top 3 |
|---|---|---|---|---|---|---|---|
| By page | 79.8% (71%-87%) | 81.9% (73%-88%) | 83.0% (74%-89%) | 0.812 | 79.8% (71%-87%) | 80.9% (72%-88%) | 720 |
| By size | 71.3% (61%-79%) | 79.8% (71%-87%) | 81.9% (73%-88%) | 0.759 | 69.1% (59%-78%) | 79.8% (71%-87%) | 426 |
| By section | 76.6% (67%-84%) | 80.9% (72%-88%) | 80.9% (72%-88%) | 0.785 | 77.7% (68%-85%) | 80.9% (72%-88%) | 147 |

A passage counts only if it holds the complete evidence.

## Are the differences real?

| Measure | Compared | Difference, points | 95% interval | Only one found it | Adjusted p |
|---|---|---|---|---|---|
| Found in the first 3 | By page / by size | +2.1 | -3.2 to +7.4 | 4 / 2 | 1.00 |
| Found in the first 3 | By page / by section | +1.1 | -2.1 to +4.3 | 2 / 1 | 1.00 |
| Found in the first 3 | By size / by section | -1.1 | -6.4 to +3.2 | 2 / 3 | 1.00 |
| Found in the first 500 words | By page / by size | +1.1 | -4.3 to +6.4 | 4 / 3 | 1.00 |
| Found in the first 500 words | By page / by section | +0.0 | -4.3 to +4.3 | 2 / 2 | 1.00 |
| Found in the first 500 words | By size / by section | -1.1 | -6.4 to +3.2 | 2 / 3 | 1.00 |

Exact McNemar tests, adjusted for six comparisons (Holm).

## Found in the first 3, by kind of question

| Split | country (12) | paraphrase (20) | plain (38) | table (20) | version (4) |
|---|---|---|---|---|---|
| By page | 12 | 4 | 37 | 20 | 4 |
| By size | 12 | 4 | 37 | 18 | 4 |
| By section | 12 | 2 | 38 | 20 | 4 |

## Questions that need two passages: one search, first 5 results

| Split | Both found | At least one found |
|---|---|---|
| By page | 19 of 20 | 20 of 20 |
| By size | 14 of 20 | 19 of 20 |
| By section | 16 of 20 | 20 of 20 |

## Warning that the policies may not hold the answer

| Split | Unanswerable, warned | Answerable, wrongly warned | Separation (0.5 is chance) |
|---|---|---|---|
| By page | 10 of 14 | 29 of 94 | 0.66 |
| By size | 12 of 14 | 44 of 94 | 0.70 |
| By section | 12 of 14 | 29 of 94 | 0.74 |

## Searching only versions in force

| Split | Recall@1 with the filter | Without it | Outdated policy came first |
|---|---|---|---|
| By page | 75 of 94 | 75 of 94 | 0 |
| By size | 67 of 94 | 66 of 94 | 2 |
| By section | 72 of 94 | 69 of 94 | 3 |

## The same words in 5 other page layouts

| Split | Found in the first 3, lowest to highest | Found in the first 500 words, lowest to highest |
|---|---|---|
| By page | 80.9% to 83.0% | 80.9% to 81.9% |
| By size | 78.7% to 79.8% | 78.7% to 79.8% |
| By section | 80.9% to 80.9% | 80.9% to 80.9% |
