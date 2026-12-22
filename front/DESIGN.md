# DOXA TALENT — Design System Specification (`DESIGN.md`)

> Crafted following the `awesome-design-md` specification and `unslop` redline standards.

## 1. Visual Theme & Atmosphere
- **Aesthetic:** Warm, editorial, high-craft enterprise recruitment workspace.
- **Philosophy:** Calm precision over visual noise. Generous whitespace, crisp `1px` hairline borders, tabular numerals, and purposeful warm accents (`#f5a25d` amber-peach & `#a9b77e` sage) that guide attention without shouting.
- **Elevation:** Flat-first with ultra-subtle layered shadows only on floating overlays, modals, and dropdowns (`0 4px 20px -4px rgba(43, 43, 43, 0.08)`).

## 2. Color Tokens
| Token | Hex | Usage |
| :--- | :--- | :--- |
| `--color-canvas` | `#ffffff` | Primary workspace canvas |
| `--surface-subtle` | `#faf9f7` | Sidebar, table headers, subtle containers |
| `--palette-peach` | `#fdebdd` | Editorial identity panel & warm callout cards |
| `--palette-primary` | `#f5a25d` | Active navigation pill, primary brand accent |
| `--palette-secondary` | `#a9b77e` | Primary action buttons, positive validation |
| `--palette-text` | `#2b2b2b` | Primary ink (headings, body, labels) |
| `--palette-text-secondary` | `#767470` | Secondary ink (eyebrows, metadata, subtitles) |
| `--palette-border` | `#eae8e4` | Crisp 1px hairline borders |
| `--palette-pending` | `#f6c957` | Pending / warning states |
| `--palette-danger` | `#a82414` | Destructive actions & rejection states |
| `--palette-info` | `#135cb0` | Clarification & informational badges |

## 3. Typography
- **Primary UI:** `IBM Plex Sans` (`400`, `500`, `600`, `700`) with `tabular-nums` on all KPI counters, dates, and scores.
- **Display:** `Krona One` for hero statements on authentication screens.
- **Editorial Subtitle:** `Inika` for warm brand taglines.
- **Scale & Tracking:**
  - Page `h1`: `28px` / `36px`, `font-bold`, `tracking-[-0.025em]`
  - Eyebrows: `11px`, `font-semibold`, `uppercase`, `tracking-[0.08em]`, muted ink
  - Body: `14px` / `22px`

## 4. Motion Architecture (Framer Motion)
- **Spring Physics (Micro-interactions & Shared Layout):** `type: "spring", stiffness: 420, damping: 32, mass: 0.8`
- **Page Transitions:** Subtle vertical settle (`y: 6 -> 0`, `opacity: 0 -> 1`, `duration: 0.22s`, `ease: [0.22, 1, 0.36, 1]`).
- **Sidebar Active Indicator:** Shared `layoutId="sidebar-active-pill"` for fluid navigation transitions.
- **Modals & Floating Popovers:** `AnimatePresence` with backdrop fade (`0.18s`) and spring scale (`0.96 -> 1`).
- **Accessibility:** Wrapped in `<MotionConfig reducedMotion="user">` at the application root.
