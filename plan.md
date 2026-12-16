# Advocate Bail Assistant: Project Plan

Owner: Akash Bhalshankar
Focus: Telangana criminal advocates, bail first (NDPS and other non-bailable offences)
Status: Demo v0 published (PWA). Masking, local research, and template drafting are implemented; local AI case analysis is being added.

---

## 1. Goal

Help an advocate get bail faster by giving, from the case details alone:

1. The correct bail route and section (BNSS, with old CrPC number).
2. A searchable library of Supreme Court / Telangana High Court bail judgments, with citations and paragraphs.
3. A petition draft that cites those judgments with numbered references.
4. A list of likely prosecution objections with replies, and a one-page argument note.

Two promises that decide the whole design:

- Client data stays private (masking before any LLM, local storage, encrypted vault).
- No invented law (every citation must exist in the local database, "citation guard").

## 2. Phases

| Phase | What | Output | Status |
|---|---|---|---|
| 1 | Bail PWA demo | Single web app: case, route, research, petition, hearing | v0 live |
| 1b | Demo polish | Dashboard, deadline chip, quantity meter, mask toggle, Telugu labels | next |
| 2 | Masking engine | Python module: mask, vault, unmask, leak check, tests | implemented |
| 3 | Research engine | Local DB of judgments, keyword search; semantic search later | implemented / expanding |
| 4 | AI-assisted case workflow | Local Ollama analysis, local authority retrieval, advocate review, citation-guarded template draft | in progress |
| 5 | Offline desktop app | Same UI in pywebview or Tauri, Ollama local model, PyInstaller .exe | later |
| 6 | Updates and hosting | Signed update packs, latest.json check, free hosting | later |

Rule: finish and show each phase to the advocate before starting the next.

## 3. Decisions already made

- Palette 1: navy, cream, gold (see section 5).
- Demo is web/PWA only. Desktop is later.
- Masking uses no LLM: regex, Presidio, spaCy, Indian names list, IndicNER (for Telugu), fuzzy matching.
- Mask tokens are role plus number: `[ACCUSED_1]`, `[VICTIM_1]`, `[WITNESS_2]`, `[ADDRESS_1]`, `[PHONE_1]`, `[PLACE_1]`.
- Keep legally useful facts unmasked (sections, dates, quantities, court names). Mask only PII: names, addresses, phone, email, PAN, Aadhaar, vehicle numbers, bank accounts, places of incident.
- Real values live only in an encrypted local vault. After the LLM replies, the unmasker puts them back.
- Local-first. No hosting spend until the advocate approves the demo.

## 4. Tech stack

Demo (Phase 1):
- Plain HTML, CSS and JS in one `index.html`, plus `manifest.webmanifest`, `sw.js`, `icon.svg`.
- Host free on Cloudflare Pages or GitHub Pages so it can be installed as a PWA.

Backend and desktop (Phases 2 to 5):
- Python 3.11+, FastAPI (local server)
- React + Vite + Tailwind (UI), same look as the demo
- pywebview for the first desktop shell (Tauri later if needed)
- SQLite with FTS5 (cases, judgments, keyword search)
- sqlite-vec or Chroma (vectors); embeddings: bge-m3 or multilingual-e5-small (English and Telugu)
- Masking: re, Presidio, spaCy, rapidfuzz, AI4Bharat IndicNER
- OCR and PDF: Tesseract (eng, tel), PyMuPDF, pdfplumber
- Local LLM: Ollama, Qwen2.5 7B (slow on a no-GPU laptop, use a 3B model while testing)
- Optional cloud LLM: Claude API, only ever on masked text
- Documents: python-docx
- Security: cryptography (Fernet) with an argon2 password-derived key
- Packaging: PyInstaller (+ Inno Setup installer)

Dev machine note: Windows laptop, no GPU, so keep models small during development.

## 5. Design system (palette 1)

Colors:

| Token | Hex | Use |
|---|---|---|
| navy | #1F3A5F | header, primary buttons, headings |
| cream | #F6F1E7 | app background |
| card | #FFFDF8 | cards |
| paper | #FFFFFF | petition page |
| gold | #B8893B | accents, selected items, toggles |
| ink | #1D2433 | body text |
| muted | #6B7280 | secondary text |
| line | #E4DCCB | borders |
| ok | #2F7D4F | verified |
| warn | #A8571C | verify / caution |
| bad | #A63232 | deadline, s.37 risk, objections |

Dark mode (night reading): background #141A26, card #1B2333, ink #ECE8DC, navy becomes #7FA6D9, gold #D4A85A.

Type: Georgia / Times for petitions and judgments, system sans for UI. Telugu: Noto Sans Telugu.

Layout: bottom tab bar on mobile, side menu on desktop. Large touch targets. Respect `prefers-reduced-motion`.

Widgets to build or finish:

1. Deadline chip (red): "Default bail in N days", on every case.
2. Route card: bail type, section, coloured s.37 strip.
3. Quantity meter: small / intermediate / commercial bar with the seized weight marked.
4. Judgment card: name, citation, court and date, one-line holding, verified badge, "Use in petition" toggle.
5. Authorities tray: floating "N selected" bar that opens the list.
6. Petition paper: white page, copy and DOCX export, optional advocate letterhead.
7. Objection and reply cards: red objection, green reply.
8. Case timeline: arrest, remand, charge sheet, hearings.
9. Mask toggle: switch between real and masked text, with lock icon.
10. Search bar with filter chips: NDPS, s.37, prolonged custody, s.67, default bail, anticipatory.

Screens: Dashboard, Case, Route, Research, Petition, Hearing, Library, Settings (language: English / Telugu).

## 6. Target folder structure

```
advocate-app/
  README.md
  plan.md
  requirements.txt
  main.py                    # desktop entry
  config.py
  app/
    ui/                      # screens
    masking/
      detectors/             # regex.py, ner.py, legal_rules.py, indic_names.py
      masker.py
      unmasker.py
      vault.py
      leak_check.py
    bail/
      rules.py               # bail type and section, NDPS s.37
      default_bail.py        # 60/90/180 day counter
      checklist.py
    research/
      ingest.py              # PDF to text to paragraphs to tags
      search.py              # FTS5 + embeddings
      citation_guard.py
    drafting/
      templates/
      generator.py
      export_docx.py
    llm/
      local.py               # Ollama
      cloud.py               # optional API
    utils/                   # ocr.py, pdf.py, crypto.py
  data/
    acts/  judgments/  index/  updates/
  cases/
    CR-123-2026/
      original/  masked/  vault.enc  output/
  scripts/                   # download_aws.py, build_index.py
  tests/
  web-demo/                  # Phase 1 PWA (index.html, manifest, sw.js, icon.svg)
```

`data/` is shared law. `cases/` is private client data and must be git-ignored.

## 7. Bail rules (Phase 1 logic, must be verified by an advocate)

Bail types (BNSS 2023, old CrPC in brackets):

- Bailable offence: s.478 (436)
- Regular bail, non-bailable: s.480 (437), s.483 (439)
- Anticipatory bail: s.482 (438)
- Default (statutory) bail: s.187(3) (167(2))
- Bail on appeal / suspension of sentence: s.430 (389)
- Undertrial max detention: s.479 (436A)
- Arrest safeguards: s.35 BNSS (41, 41A)

Route decision order:
1. Offence bailable and arrested: s.478.
2. Not arrested: anticipatory, s.482.
3. Arrested, charge sheet not filed, days in custody over the limit: default bail, s.187(3).
4. Otherwise regular bail: s.483 (High Court or Special/Sessions Court), s.480 (Magistrate).

Default bail limit (days):
- NDPS commercial quantity: 180 (s.36A(4), extendable to one year on the PP's report)
- NDPS small or intermediate: 60
- Other offences: 90 if death, life or minimum 10 years, else 60
- Verify the intermediate-quantity rule with the advocate (Rajeev Chaudhary line of cases).

NDPS quantity table (grams, small / commercial). Category: below small = small, above commercial = commercial, otherwise intermediate. Verify against the current notification:

| Substance | Small | Commercial |
|---|---|---|
| Ganja | 1000 | 20000 |
| Charas / Hashish | 100 | 1000 |
| Heroin | 5 | 250 |
| Cocaine | 2 | 100 |
| MDMA | 0.5 | 10 |
| Opium | 25 | 2500 |
| Methamphetamine | 2 | 50 |
| Morphine | 5 | 250 |
| LSD | 0.002 | 0.1 |

Section 37 NDPS (twin conditions) applies to commercial quantity and to ss.19, 24, 27A. It does not apply to small and intermediate quantity.

## 8. Judgment library

Record schema:

```
id, name, citation, court, date, bench,
tags[] (ndps, s37, s67, prolonged, art21, default, anticipatory, general),
side (accused | prosecution),
holding (short, in own words),
paragraphs[] (para no, text),
verified (0/1), source_url, added_by
```

Seed list used in the demo. "Found" means the citation was found in online sources during the build. "Verify" means check against the official report before use.

| Case | Citation | Use | Status |
|---|---|---|---|
| Mohd. Muslim @ Hussain v. State (NCT of Delhi) | (2023) 18 SCC 166, 2023 SCC OnLine SC 352 | s.37 and prolonged custody | Found |
| Rabi Prakash v. State of Odisha | 2023 SCC OnLine SC 1109 | prolonged custody over s.37 | Found |
| Dheeraj Kumar Shukla v. State of U.P. | 2023 SCC OnLine SC 918 | long custody | Found |
| Union of India v. K.A. Najeeb | (2021) 3 SCC 713 | Art. 21, prolonged detention | Found |
| Hussainara Khatoon v. Home Secretary, Bihar | (1980) 1 SCC 81 | speedy trial | Found |
| Tofan Singh v. State of Tamil Nadu | (2021) 4 SCC 1 | s.67 statement inadmissible | Found |
| Satender Kumar Antil v. CBI | (2022) 10 SCC 51 | bail guidelines, categories A to D | Found |
| Sanjay Chandra v. CBI | (2012) 1 SCC 40 | bail is not punishment | Found |
| Union of India v. Md. Nawaz Khan | (2021) 10 SCC 100 | prosecution side, s.37 | Found |
| Union of India v. Rattan Mallik | (2009) 2 SCC 624 | prosecution side, s.37 | Found (check holding) |
| Union of India v. Shiv Shanker Kesari | (2007) 7 SCC 798 | meaning of "reasonable grounds" | Found |
| Gudikanti Narasimhulu v. PP, High Court of A.P. | (1978) 1 SCC 240 | bail not jail | Verify |
| Arnesh Kumar v. State of Bihar | (2014) 8 SCC 273 | arrest safeguards | Verify |
| Gurbaksh Singh Sibbia v. State of Punjab | (1980) 2 SCC 565 | anticipatory bail | Verify |
| Sushila Aggarwal v. State (NCT of Delhi) | (2020) 5 SCC 1 | anticipatory bail, no time limit | Verify |
| Uday Mohanlal Acharya v. State of Maharashtra | (2001) 5 SCC 453 | default bail | Verify |
| Rakesh Kumar Paul v. State of Assam | (2017) 15 SCC 67 | default bail | Verify |
| State of Kerala v. Rajesh | (2020) 12 SCC 122 | prosecution side, s.37 | Verify |

To add: Telangana High Court bail and NDPS judgments (the advocate supplies favourites).

## 9. Masking spec (Phase 2)

Detection layers (take the union of all, favour over-masking):
1. Regex for structured IDs: Aadhaar (with Verhoeff checksum), PAN, phone, email, bank account, IFSC, vehicle number, passport, voter ID, GSTIN, pincode, DOB, FIR / crime numbers (keep the crime number only if the advocate allows).
2. Legal-pattern rules: names after S/o, D/o, W/o, R/o, Mr., Smt., Sri, and around accused, petitioner, complainant, witness, PW/LW. Addresses: "H.No ..., Colony, City".
3. NER: Presidio + spaCy, plus AI4Bharat IndicNER for Telugu script.
4. Indian names list (gazetteer) for common first names and surnames.

Alias handling: once a name is found, search the whole text for its parts, initials, and Telugu form. All share one token.

Tokens: stable and unusual format, e.g. `[ACCUSED_1]`. Role is auto-detected, then confirmed by the advocate in the review screen. If a person has two roles, keep the first.

Vault: per case, encrypted, local only. Holds token to real value, with variants.

Review screen: highlights every hit, accept or reject each one, add a missed word with one click, "mask all occurrences".

Leak check (before anything is sent to an LLM): re-scan the masked text for every real value in the vault, plus leftover patterns (10-digit numbers, capitalised names). Block the send if anything is found.

Unmask: replace tokens in the LLM output, tolerating small changes (`[ACCUSED_1]'s`, `Accused 1`, lowercase). Flag unknown tokens or new names the LLM invented. Never send the vault or originals to the LLM.

Scanned files: Tesseract OCR first (English + Telugu), then the same layers; use fuzzy matching for OCR errors.

Accuracy note: perfect automatic masking is not possible, so the review step and the leak check are required, not optional.

## 10. Research engine (Phase 3)

Sources (collect once online, then keep offline):
- Bare acts: India Code (indiacode.nic.in). BNSS, BNS, BSA, NDPS, CPC, Telangana Acts.
- Supreme Court judgments: SC website and the AWS Open Data "Indian Supreme Court Judgments".
- High Court judgments: eCourts judgments portal, TS High Court site, and the AWS Open Data "Indian High Court Judgments".
- Indian Kanoon: manual lookups only. Do not bulk-scrape.
- Do not try to bypass captchas or bot checks. Download a small set by hand where needed.
- Confirm dataset links and licences before use.

Pipeline (script, repeatable):
1. Download PDFs and metadata.
2. Extract text (OCR if scanned), split by paragraph, keep paragraph numbers.
3. Tag by issue using keyword rules (and optionally a small local model).
4. Store in SQLite (FTS5) and a vector index.
5. Build monthly update packs with a manifest.

Start small: about 100 bail and NDPS judgments plus 4 bare acts, then grow.

Search: keyword (exact case names, sections) plus semantic (meaning). Results show the paragraph and a link to the full judgment.

## 11. Drafting and citation guard (Phase 4)

Current flow: upload and extract locally; advocate corrects the extracted text; review and apply masking; block the agent call unless the leak check passes; extract and confirm facts; analyze only the masked text and confirmed facts with local Ollama; retrieve candidate authorities and paragraphs from the local SQLite library; show suggested grounds and weaknesses for advocate review; advocate selects authorities; generate the petition with the existing template and citation guard; unmask only for the password-protected DOCX export.

Local agent settings:
- Default model: `qwen2.5:7b`; set `BAIL_OLLAMA_MODEL` to choose another installed Ollama model.
- Default Ollama endpoint: `http://127.0.0.1:11434`; `BAIL_OLLAMA_URL` can override it for a local Ollama instance.
- The model does not choose uncited authorities from memory. Authority candidates and paragraphs come from the local library, and the advocate selects what to rely on.
- Agent analysis is preliminary. The advocate must verify extracted facts, legal propositions, authority text, and the final draft. The app does not predict or guarantee a bail outcome.

Citation guard rules:
- Every case name and citation in the draft must exist in the local database.
- Every quoted line must match the stored text.
- Anything not found is flagged "unverified" and removed or shown in red.
- The LLM may only use authorities passed to it. It must not add others from memory.

Output pack:
- Petition (DOCX)
- Authorities table: case, citation, paragraph, one-line proposition
- Likely prosecution objections with replies
- One-page argument note for the hearing

## 12. Phase 1b: demo polish (do this next)

Tasks, in order:
1. Add the dashboard screen: today's hearings, default-bail deadlines running out, recent cases (sample data).
2. Add the red deadline chip on the case header and the route card.
3. Add the quantity meter widget on the route screen.
4. Add the authorities tray (floating "N selected").
5. Add the mask toggle (UI only, with sample masked text).
6. Add Telugu labels for the main buttons and headings (language switch in Settings).
7. Add DOCX export for the petition (docx library in the browser, or a simple RTF/HTML download if blocked).
8. Add dark mode check and mobile check (380px width).
9. Deploy to Cloudflare Pages or GitHub Pages so the PWA can be installed.

Acceptance:
- Entering the sample case gives the route, 5 or more suggested authorities, a petition with `[1]`, `[2]` references, and objections.
- Changing quantity from 3 kg to 25 kg ganja switches s.37 on and the default-bail limit from 60 to 180 days.
- Works offline after the first load (service worker).
- Works at 380px width with no horizontal scroll.

## 13. Tests

- Bail rules: unit tests for each route, each quantity category, and the day limits.
- Masking: a fixture set of fake case documents with known PII; check recall (no real value left) and that unmask restores the original exactly.
- Leak check: must block when a real name is left in the masked text.
- Citation guard: a draft with a made-up case must be flagged.
- Search: known queries ("section 37 prolonged custody") must return the expected judgments.

## 14. Security and privacy

- Client data never leaves the advocate's machine except masked text, and only if they allow the cloud LLM.
- Vault is encrypted (Fernet, argon2 key from a password).
- `cases/` is git-ignored and excluded from update packs.
- No analytics on case content.
- Plain-language note in the app: it is an assistant, and the advocate is responsible for the final filing.
- Check obligations under the DPDP Act and advocate confidentiality before selling it.

## 15. Costs and hosting

- Build and local testing: Rs 0 (all free tools).
- Later, approximate (verify current prices): domain about Rs 800 to 1,000 a year; hosting and update packs free on Cloudflare or GitHub; Windows code-signing certificate optional, about Rs 10,000 to 25,000 a year; cloud LLM pay per use, only if wanted; a GPU laptop for stronger local AI is optional.
- Do not spend on hosting until the advocate has tried the demo.

## 16. Versions and updates (Phase 6)

Three things are versioned separately: app (1.2.0), data (2026.12), model.

Update pack: `manifest.json` with version, checksum, and signature. The app verifies the signature, backs up, installs, migrates the database, and rolls back on failure. `cases/` is never touched.

Online machines check a small `latest.json` on free hosting at startup and offer a one-click update. Offline machines install packs from a pendrive. Add a `minimum_version` field so very old builds must update.

## 17. Risks

- Hallucinated or wrong citations: citation guard, "verify" badges, advocate review.
- Wrong section numbers or quantity tables: advocate verifies before the pilot.
- Names missed by masking: review screen and leak check.
- Slow local LLM on a no-GPU laptop: small models, make search and templates work without AI.
- Source terms (Indian Kanoon, eCourts): use open datasets and official sources, no captcha bypass.
- Over-promising: describe it as a research and drafting aid, never as a guarantee of bail.

## 18. How to work in VS Code with Claude Code

Setup:
```
mkdir advocate-app && cd advocate-app
git init
python -m venv .venv && .venv\Scripts\activate
```
Add this plan as `plan.md`. Add a `.gitignore` with `cases/`, `data/judgments/`, `.venv/`, `*.enc`.

First prompt to give Claude Code:

> Read plan.md. Start with Phase 1b only. Work through the task list in section 12 one item at a time, show me the result of each, and wait for my approval before the next. Use palette 1 from section 5. Do not add features that are not in the plan. Ask me before changing the stack.

Later prompts, one per phase:
- Phase 2: "Build the masking module from section 9 with tests. Start with regex detectors and the vault. Show me the test results before adding NER."
- Phase 3: "Build scripts/download_aws.py and ingest.py from section 10. Start with 100 judgments and show me the search results."
- Phase 4: "Build the drafting flow and citation guard from section 11."

Working rules for the coding agent:
- Keep answers and commit messages short.
- Discuss the plan first, then build.
- Do not create or share zip files unless asked.
- Never log or print real PII. Use fake data in tests.

## 19. Open questions for the advocate demo

1. Which bail types does he handle most (NDPS, 138 NI Act, 498A, others)? Add them next.
2. Does he want Telugu petitions, or English with Telugu summaries?
3. Which Telangana High Court and Special Court judgments does he rely on most? Add them to the library.
4. What letterhead and format does he use for petitions?
5. Would he use it on a phone, a laptop, or both?

## 20. Accuracy safeguards implemented

- Bail route outputs carry a versioned ruleset, calculation date, source links, and a review-required notice. The app does not automatically sync or certify the law table.
- The route engine abstains when core status/fact inputs are missing or dates conflict; NDPS section 36A(4) extension details are requested before indicating possible default bail after 180 days.
- Fact extraction returns source snippets and marks values for confirmation; conflicting arrest dates are surfaced.
- Authorities need an HTTPS .gov.in / .nic.in verification link and advocate identity before they count as verified. Re-ingesting changed judgment text or metadata clears verification.
- AI arguments retrieve only source-linked verified authorities. Citation/quote checks include verification state, and DOCX export is blocked when those checks fail.
- Agent analysis records model, ruleset, masked-document hash, authority IDs and source links in the encrypted case audit history.
- `accuracy/` and `scripts/` include advocate-reviewed route and retrieval benchmark harnesses. They need an advocate-labeled benchmark before accuracy percentages are meaningful.
