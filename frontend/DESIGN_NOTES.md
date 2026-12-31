# Design notes

Look and feel adopted from the Anka reference frontend (Next.js + Tailwind v4). Only visual
decisions are taken over. Tokens live in `packages/ui-tokens` and are the single source of truth
for web (Tailwind theme) and mobile (React Native styles).

## Colour

| Role                              | Token                                | Hex                   |
| --------------------------------- | ------------------------------------ | --------------------- |
| Primary (header, buttons, titles) | `primary`                            | `#522010`             |
| Primary hover                     | `primaryContainer`                   | `#6e3524`             |
| Accent on primary                 | `onPrimaryContainer`                 | `#ef9f88`             |
| Selection / soft highlight        | `primaryFixed`                       | `#ffdbd1`             |
| Secondary                         | `secondary`                          | `#8c4b52`             |
| Tertiary (neutral dark)           | `tertiary`                           | `#2b3034`             |
| Page background / cards           | `background`, `surface`              | `#fcf9f8`             |
| Dashboard page background         | `surfaceContainerLow`                | `#f6f3f2`             |
| Text                              | `onSurface` / `onSurfaceVariant`     | `#1c1b1b` / `#53433f` |
| Borders                           | `outlineVariant` (outline `#86736e`) | `#d8c2bc`             |
| Error / Success                   | `error` / `success`                  | `#ba1a1a` / `#059669` |

Full set in `packages/ui-tokens/src/index.ts`.

## Typography

- Headlines: Manrope (400, 600, 700, 800). Page title: 30px bold, `primary`.
- Body and labels: Work Sans (300 to 600). Base 14px; secondary text 14px `onSurfaceVariant`.
- Micro labels: 9 to 11px, uppercase, letter spacing 0.2em, semibold.
- Icons: Material Symbols Outlined (web). Mobile needs an equivalent icon font.

## Shape, spacing, elevation

- Square corners by default (radius 0). Scale: 2, 4, 8, 16 px. Status chips are square.
- Cards: `surface` background, 1px `outlineVariant` border, no shadow. Header and tab
  separators use 2px borders.
- Shadows (rare): card `0 4px 20px rgba(28,27,27,.08)`, hover `0 10px 40px rgba(28,27,27,.12)`.
- Spacing scale 4, 8, 12, 16, 24, 32. List rows use 16px padding, `space-y-3` between rows.

## Layout

- Sticky header 56px, `primary` background, white text at 60% opacity (100% on hover/active),
  2px bottom border in `primaryContainer`. Active item: 15% white fill and 2px white bottom border.
- Content: max width 1280px, 24px side padding, background `surfaceContainerLow`.
- Small screens: header nav becomes a horizontally scrolling tab row.

## Component patterns

- Primary button: solid `primary`, white text, 14px bold, optional leading icon, square,
  hover `primaryContainer`. Secondary: `surfaceContainerLow` fill, `onSurfaceVariant` text.
- Icon buttons: square, `surfaceContainerLow` fill, hover `outlineVariant` at 30%.
- List row: bordered card, optional 80x64 thumbnail, bold `primary` title, status chip,
  grey meta line, icon actions at the right.
- Status chip: `px-2.5 py-0.5`, 12px bold, tinted background with icon
  (neutral grey, amber pending, green done, red failed).
- Empty state: bordered box, 60px `outline` icon, bold title, grey sentence, one primary button.
- Do not copy: the Anka `components/ui` primitives (generic blue Tailwind), global `zoom: 0.85`.

## Chat and sign-in (redesign)

Chat (`/chat`) and sign-in/invite (`AuthForm`) follow the "Inhouse interface redesign" canvas, a
softer variant of the tokens above; the other pages keep the square look for now.

- Same colour tokens; Work Sans semibold headings instead of Manrope.
- Rounded: rows and buttons `rounded-lg` (8px), message box, bubbles and menus `rounded-xl`/14px.
- Chat: white edge-to-edge page (`h-app-fill app-bleed`), chat history column in
  `surface-container-low`, answers as Markdown (`AnswerText`: tables, lists, bold, formulas; never links, images
  or HTML, since answers can repeat document text) with numbered source badges, a sources list and a
  source preview panel (beside the chat from `xl`, a sheet below that).
- The note group is picked in the message box; it is fixed once a chat has messages.
- Sign-in: brown brand panel (from `lg`) and a 360px form, 48px fields with an eye toggle.
