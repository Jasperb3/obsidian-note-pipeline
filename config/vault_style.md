# Vault Style Guide

## Purpose
Personal PKM vault, focused on trading strategies, finance, and broad intellectual reference.

## Folder Structure

- `01-TRADING/` — Trading strategies, analysis, and journal entries
  - `Strategies/Breakout` — Breakout trading strategies
  - `Strategies/Momentum` — Momentum trading strategies
  - `Strategies/Options` — Options strategies
  - `Strategies/Scalping` — Scalping strategies
  - `Strategies/Forex` — Forex strategies
  - `Strategies/Beginners` — Beginner-friendly strategies
  - `Analysis` — Market analysis notes
  - `Journal` — Trading journal entries
- `02-FINANCE/` — Finance and investing
  - `Investing` — Long-term investing notes
  - `Hedging` — Hedging strategies and concepts
- `03-RESOURCES/` — Broad reference material
  - `Mathematics` — Math concepts relevant to trading/finance
  - `Mindset` — Psychology, habits, decision-making
  - `Philosophy` — Philosophical frameworks
  - `Politics` — Political analysis
  - `Science` — Scientific concepts
  - `Technology` — Tech and tools
  - `History` — Historical events and lessons
  - `Psychology` — Psychological research
  - `Language-Literature` — Language, writing, literature
  - `Media-Communications` — Media, PR, communications, the media landscape
  - `Business` — Business strategy, entrepreneurship, leadership
  - `Marketing` — Marketing, branding, content, audience growth
- `04-PROJECTS` — Active projects
- `05-AREAS` — Ongoing areas of responsibility
- `06-ARCHIVE` — Archived notes
- `07-MAPS` — Maps of content (MOCs)

## Note Format

Every note must have YAML frontmatter:

```yaml
---
title: "Title Case Note Title"
created: YYYY-MM-DD
modified: YYYY-MM-DD
tags:
  - domain/subtag
  - type/notetype
  - source/sourcetype
status: seedling | growing | evergreen
aliases: []
---
```

## Tags

Use lowercase, slash-separated hierarchy. No `#` prefix in frontmatter.

**Status values:**
- `seedling` — brief raw idea, early capture
- `growing` — summarised external source, developing idea
- `evergreen` — polished, long-form reference note

## Writing Style

- Use H2 (`##`) for sections within a note. Never H1 inside the body (H1 = title).
- Be substantive but not padded. Extract key claims, evidence, takeaways.
- For external sources: always include a source link at the top of the body.
- Prefer wikilinks `[[Note Title]]` for internal references.
- Related Notes section always at the bottom, using wikilinks.

## Maps of Content (MOCs)

Every non-archive note should link to its domain MOC:
- Trading notes → `[[MAP - Trading Strategies]]`
- Finance notes → `[[MAP - Finance and Investing]]`
- Resources notes → `[[MAP - Resources and Reference]]`

## Filename Conventions

- Title Case, spaces allowed
- No special characters except hyphens and spaces
- Max 80 characters
- No emoji, no em-dashes in filenames
