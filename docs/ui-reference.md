# UI reference: patterns to reuse

Studied live (logged-in test accounts) on plotparty.ai and cloud.comfy.org, plus the Wan2.2 fixture. Screenshot of the graph: `docs/ui-reference/wan22-graph-reference.png`.

## Plot Party

**Design tokens (measured)**
- Background `#0a0a0a`, foreground `#ededed`, home floor `#0c0c0e`. Sidebars/panels slightly lifted with 1px low-contrast borders.
- Fonts: "Mozilla Text" (body), "Reddit Sans" (display). We use Inter/system fallback.
- Pill-shaped buttons (radius full). Primary on dark = white pill with dark text (`Import zip`); hero CTA = orange (`#ff6a2a`-ish) pill.
- Accent: orange for primary action/brand highlight, purple for the Drama Studio agent label and send button.

**Home**
- Collapsible left nav (workspace switcher, Home, My Projects, Tools, Agents), centered hero "Hey director, what shall we create today?", large prompt box with mode chips and skill chips, "What's New" and "Featured Projects" card carousels, credits badge + Pricing top right.

**Studio** (`/studio/:id`)
- Top bar: back arrow, project title (editable pencil), `49 files · 9 folders · 175.9 MB`, then Share, Cast, Project memory, Import zip (white pill), help, Pricing, credits (lightning + number).
- Left: "Filter files" input + icons (new folder, upload, expand, collapse). Tree of folders (Audio, Characters, Episodes, Films, Scenes) with file icons by type and right-aligned sizes. Bottom pinned "Archive" card (count, "newest first").
- Center: tabs (Overview, plus Films/Scenes/Episodes folder tabs). Overview = "What are you making?" with video-model dropdown, prompt box with `@ File` and `/ Skill`, mode (Manual), quality (Ultra), round send button; then an "All tools" grid of icon cards (Script editing, Image generation, Video generation, Upscale, Audio, Depth motion, Sequence, Compare); then "Recent generations" thumbnails (video thumbs with play badge). Folder tab = thumbnail grid with All/Images/Videos/Files filters, Select all, Subfolders.
- Right: Agent panel (history, new chat, collapse icons), empty state "Start a conversation" + purple New chat button; in chat, welcome summary + lettered option cards + free text + bind-folder control.

## ComfyUI (Comfy Cloud)

**Tokens (measured)**: canvas bg `#171718` with dot/grid; node surface `#262729`; node border `#55565e`; widget/input bg `#222`; text `#ddd`; muted `#8a8a8a`; primary blue `#0b8ce9` (Run button); font Inter; widget gap 4px.
- Top-right: run-count stepper, blue **Run** button with dropdown, Job Queue panel (Finished in 2m 58s with thumbnail), runs-left badge.
- Left rail: Assets, Nodes, Models, Workflows, Apps, Templates.
- Nodes: rounded card, header with collapse chevron + title; typed ports on edges with label (IMAGE, MASK, VIDEO) and colored dots; wires are splines colored by type.
- Subgraph node shows promoted widgets: multiline `prompt` textarea, number widgets with `-`/`+` steppers (width, height, duration), `noise_seed` with randomize icon, combo dropdowns (models), toggle (`enable_turbo_mode`), footer **Enter subgraph**.
- Load Image: combo of filenames, folder-upload icon, image preview ("Loading...").
- Markdown note nodes (Model Links, VRAM Usage) render markdown inside the node.
- Bottom-right: minimap (blue rectangles per node, viewport frame), zoom %, fit view, select/pan modes.

## What we reuse
| Area | Pattern |
|---|---|
| Shell | Plot Party top bar, file tree, tabs, thumbnail grid, agent panel |
| Canvas | ComfyUI dark canvas, node card, typed-colored ports/wires, widget rows, subgraph enter, minimap, blue Run |
| Chat | Lettered option cards, free-text box, bind-folder chip, video model selector |
| Landing | Plot Party centered hero, orange pill CTA, card rows |
| Tokens | Page `#0a0a0a`; canvas `#171718`; node `#262729`; accent orange (brand/CTA) and blue (Run) |

## Port type colors (our palette)
IMAGE `#64b5f6`, VIDEO `#ba68c8`, LATENT `#ff9cf9`, CONDITIONING `#ffa931`, MODEL `#b39ddb`, CLIP `#ffd500`, VAE `#ff6e6e`, STRING `#77c777`, INT/FLOAT `#6fa8dc`, BOOLEAN `#c0c0c0`, MASK `#81c784`, default `#9a9a9a`.
