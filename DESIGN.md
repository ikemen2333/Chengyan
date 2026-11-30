# Design System Specification: 澄言 (Chengyan) Desktop Tutor

> Warm Editorial Precision design system — calm daylight reading room, crisp hairline surfaces, and unified monochrome primary actions.

## 1. Visual North Star & Atmosphere
- **Archetype**: Editorial Academic Atelier (inspired by Claude Desktop, Apple macOS Sequoia, Linear, and NotebookLM).
- **Anti-Slop Principle**: Zero electric SaaS blue washes (`#2563eb` / `#e8f0fe`), zero muddy drop-shadow halos on flat surface cards, zero nested box-in-box HTML tables, and zero mismatched button heights in toolbars.
- **Surface Philosophy**: Warm alabaster neutrals (`#fcfcfa` / `#f4f4f1`) establish hierarchy purely through **tonal surface shifts** (`canvas_alt` → `side` → `window` → `surface`) and crisp `1px` hairlines (`#e4e4e0` / `#ededeb`).

## 2. Unified Color Palette & Semantic Tokens

| Token | Cloud (`云白` Default) | Sand (`暖砂`) | Sage (`青雾`) | Night (`夜色`) | Role |
|---|---|---|---|---|---|
| `window` | `#fcfcfa` | `#fdfbf7` | `#fbfdfc` | `#13151a` | Primary reading canvas |
| `canvas_alt` | `#f4f4f1` | `#efe9df` | `#e8f0ec` | `#0e1015` | Dialog / Settings / KB canvas |
| `side` | `#f5f5f2` | `#f4eee4` | `#eef5f1` | `#161920` | Sidebar / navigation rail |
| `surface` | `#ffffff` | `#fffefa` | `#ffffff` | `#1c2028` | Elevated cards, popups, composer |
| `soft` | `#efefec` | `#ece5da` | `#e6f0eb` | `#242934` | Tonal pill fills, table headers, callouts |
| `hover` | `#e7e7e3` | `#e2d8c9` | `#dae8e1` | `#2d3341` | Hover & selected nav states |
| `user` | `#efefec` | `#f2e4d2` | `#dff0e7` | `#252b38` | User message bubble |
| `text` | `#18181b` | `#2c2722` | `#1c2d26` | `#f1f3f7` | High-contrast primary ink |
| `muted` | `#71717a` | `#82786a` | `#667c72` | `#8891a2` | Secondary metadata & captions |
| `ink_btn` | `#18181b` | `#2c2722` | `#1c2d26` | `#f1f3f7` | Unified monochrome primary CTA |
| `accent` | `#3f5f8a` | `#9c6334` | `#2f7a5e` | `#7c9aff` | Restrained focus rings, toggles, active indicator |

## 3. Component Rules
1. **Unified Primary CTAs (`#primary` & `#sendCircle`)**: All primary action buttons (Send arrow, Settings Done, Library Add File / Done) share the monochrome `ink_btn` surface (`#18181b` in daylight, `#f1f3f7` in Night).
2. **Cards & Structural Hairlines**: Settings cards, Knowledge Base panes, and toolbars rely on crisp `1px solid line` borders (`12px` radius) without muddy `QGraphicsDropShadowEffect` halos; only floating layers (composer capsule, popup menus) carry subtle elevation.
3. **Markdown & Previews**: Code blocks render borderless header cells (`border: 0; border-bottom: 1px solid line`) so Qt never draws phantom column dividers; tables expand smoothly to `100%` column width; chunk previews use clean horizontal hairline dividers instead of nested cards.
