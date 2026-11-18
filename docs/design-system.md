# sportsprd design system

One visual language for every board, table, chart and future data surface.
The tokens live in `frontend/static/styles.css` under `:root`; new components
must use them instead of one-off values.

## Principles

1. **Estimate first, evidence second.** The probability and the matchup are the
   card's thesis. Details, factors and reasoning are supporting layers.
2. **One card, one job.** A card answers "who is favoured, how strongly, and how
   fresh is the estimate?" Everything else opens on demand.
3. **Equal rhythm.** Cards in a row share height; tables share column rules;
   panels share padding and section headers.
4. **Plain language.** Public copy says *win estimate*, *total-goals estimate*,
   *completed*, and *confidence*. Provider jargon (`moneyline`, raw model IDs)
   stays in the API and ops views.
5. **Quiet colour.** Ice blue is the only interactive accent. Green means a lean
   or a correct result; amber means caution; red means a miss or failure.

## Tokens

| Group | Tokens | Use |
|---|---|---|
| Space | `--space-1` 4px, `--space-2` 8px, `--space-3` 12px, `--space-4` 16px, `--space-5` 22px, `--space-6` 30px, `--space-7` 42px, `--space-8` 58px | Padding, gaps, section rhythm |
| Type | `--text-xs` 10.5px, `--text-sm` 12px, `--text-md` 14px, `--text-lg` 17px | Labels, body, card names, lede |
| Radius | `--radius-sm` 8px, `--radius-md` 14px, `--radius-lg` 18px, `--radius-pill` 999px | Inputs, cards, modals, chips |
| Layout | `--card-min` 340px, `--board-gap` 16px, `--max` 1180px | Board columns and page width |
| Colour | `--ink`, `--panel`, `--line`, `--frost`, `--muted`, `--dim`, `--ice`, `--amber`, `--green`, `--red` | Surfaces, text, state |

Type roles: Fraunces for section titles and hero; IBM Plex Sans for body;
IBM Plex Mono for labels, metrics, timestamps and table numerals.

## Components

### Section header
`h2` uses the display face; the note uses `--text-md` and `--dim`. Keep the note
to one line on desktop. Section titles name the sport or the job, never an
internal market name.

### Board
`display: grid`, `repeat(auto-fill, minmax(var(--card-min), 1fr))`,
`align-items: stretch`. Cards fill the row height.

### Game card
Order: time/game or tour → matchup → win estimate → total estimate → confidence/lean
footer → optional details. Cards use `--space-5` padding, `--radius-md`, and
`height: 100%`. Long team and player names wrap inside the card and keep a
`title` attribute for the full name. The meta line names the competition or game:
tennis shows ATP/WTA, and the esports board shows Dota 2 in the card while the
category stays Esports. Only one of Details, Factors or Reasoning may be open at
a time; opening one closes the others and the active button says `Hide details`,
`Hide factors` or `Hide reasoning`. An open card expands so its content is
visible; closed cards keep the shared fixed height. The lean chip includes the
lean confidence percentage. The name may truncate, but the percentage is a
separate non-shrinking element so it is always visible.

### Filter bar
Labels are mono uppercase; controls are pill-shaped with the same height. The
competition select depends on the location select. Counts sit at the far right
and never wrap under the controls.

### Chips
One line, `--radius-pill`, 3px × 9px padding. Use `lean` for a directional lean,
`warm` for attention, `ok` for matched, `fail` for missed.

### Likelihood lists
Sort outcome items by probability, highest first. Items aligned with the
calculated lean get the green left rule, green probability and a small dot.
Neutral match-level outcomes stay uncoloured. Show the derived-model note below
the list.

### Tables
Wrap in `.table-scroll`. Numeric columns use `.num` and the mono face. Do not
let a table widen its panel; scroll the table instead. Humanise headers and
avoid raw IDs in public views.

### Panels and charts
Panels use `--panel`, `--line`, `--radius-md`, `--space-5` padding. The backtest
grid uses equal-height panels and puts the reliability chart at the bottom so
charts align across cards.

### Ops views
Ops may show provider names, model IDs and object payloads, but values must be
formatted (`inserted 3 · updated 5`), never `[object Object]`. Use the same
tables and chips as public views.

## Copy rules

- Public: *win estimate*, *total-goals estimate*, *completed event*,
  *confidence*, *lean*, *matched/missed*.
- Internal: `moneyline`, `totals`, raw model versions, provider names.
- Do not add odds, prices, expected value, picks or recommendation language.
- Empty states say what will appear and when; errors say what failed and offer
  one retry action.

## Checklist for new features

- [ ] Uses spacing, type, radius and colour tokens.
- [ ] Cards stay equal height in a row and truncate long names.
- [ ] Public labels avoid betting jargon and raw IDs.
- [ ] Tables scroll inside their panel; no clipped columns.
- [ ] Empty, loading and error states use the shared components.
- [ ] Mobile at 390px has no horizontal overflow.
- [ ] `scripts/verify_ui.py` covers the new interaction.
