# Google Flow UI Map

## Verified Structural States (from `google_flow_adapter.ts` & `page_inspector.ts`)
```text
Google Flow (https://flow.google.com/)
├── auth_login (accounts.google.com)         --> Request human sign-in; never bypass
├── flow_dashboard (/)                       --> "+ New project" / existing project cards
│   └── flow_project_overview (/project/:id) --> Collection cards / "+ New collection"
│       └── flow_collection_editor (/project/:id/collection/:cid)
│           ├── Composer Container (bottom-center floating widget)
│           │   ├── Modality pills: Image | Text to Video | Frames to Video | Ingredients to Video
│           │   ├── Aspect Ratio pills: 9:16 | 16:9 | 1:1
│           │   ├── Prompt textbox (textarea / contenteditable)
│           │   └── Submit / Generate arrow button (rightmost button inside composer)
│           ├── Generation Grid / History (<img>, <video> elements)
│           ├── Progress / Spinner Indicators ([role='progressbar'], aria-busy)
│           └── Alerts / Quota / Rate-Limit Banners ([role='alert'], toast)
```

## Guardrails Built Into Adapter
- `GoogleFlowAdapter.findSubmitButton()` strictly scopes lookup to `getComposerContainer()` and excludes `collection|project|folder|settings|tune|help|close|back|attach|upload|frame|menu|delete|remove|clear|undo|redo|more|profile|account|share|download` so header/sidebar controls are never mis-clicked.
- `GoogleFlowAdapter.findInputElement()` scores candidates by `(rect.top * 0.5 + rect.width)` and rejects `search|collection|title|rename|filter` hints.

## Live Verified Visual Map (2026-12-28)
- `snap_e6e44bd997` (`prof_1c7b2b3b`, `flow_dashboard`, fingerprint `f4020eac`, 79 controls, authenticated)
- `snap_69ea23e021` (`prof_65f22e7d`, `flow_workspace` / Quick Flows tab, fingerprint `506663ea`, 29 controls, authenticated)
- `snap_9b8cb6aa55` (`prof_1c7b2b3b`, `flow_project_overview`, fingerprint `13ce4fa3`, 34 controls, authenticated)
- `snap_cacddfc675` (`prof_65f22e7d`, `/project/1bbc4764-.../edit/6de6d84e-...` video editor, fingerprint `96f05bea`, 24 controls, authenticated)

### Live Video Editor (`/project/:id/edit/:uuid` — verified on `prof_65f22e7d`)
- **Top Bar:** `Back` | `Editable text` | `Favorite` | `Share` | **`Download media`** | `Move to trash` | `Hide history` | `More options` | **`Done editing scene`**
- **Player Bar:** `Mute` | `Skip to previous clip` | `Play` | `Skip to next clip` | `Full screen` | `Disable loop` | `Expand prompt`
- **Timeline Toolbar:** **`Add clip`** | **`content_cut`** (*Move the playhead away from the clip edge*) | `Zoom out` | `Zoom in`
- **Video-to-Video Edit Composer:** `div[role="textbox"][aria-label="Describe how to edit this video…"]` | `Add ingredients to the prompt box` | `Start generation`

```text
Google Flow (https://flow.google.com/)
├── Top Header: Skip link | Google Flow | Download app | More options | Google apps | Google Account (<a role="button">)
├── Omni Prompt Bar: button[aria-label="Upload"] | div[role="textbox"][aria-label="Create an ad, short film, moodboard"] | button[aria-label="Start generation"]
├── Announcement Strip: "Introducing Nano Banana 3" | "Meet the new image editor" | "Layers and SVGs in Flow Tools"
├── Tabs: spark "Quick Flows" | grid_view "Projects" | school "Academy"
├── [Quick Flows Tab — verified on prof_65f22e7d]
│   ├── "Create Image" — Make an image from your idea or reference
│   ├── "Create Video" — Turn your idea or image into a video clip
│   ├── "Edit Image" — Change any detail you want in your image
│   ├── "Animate Image" — Bring a still image to life with natural motion and camera moves
│   ├── "Create Character" — Build your character, portrait to full body
│   └── "See all quick actions"
├── [Projects Tab — verified on prof_1c7b2b3b]
│   ├── "Sort projects" | "+ New project"
│   └── Project Cards: Open project: <title> (/project/<uuid>) | Edit project title | Delete project
└── [Project Workspace — verified on /project/486c136f-1403-4045-a215-ca42d79a9563]
    ├── Top Bar: Home | Editable title | Project menu | Search | All media | Images | Characters | Scenes | Advanced filters | Add media menu | Product help | Settings | Account details | Google Account
    ├── Left Sidebar: Library (+ Create collection, Untitled collection) | Tools (+ Create tool) | Trash | Collapse
    ├── Center Canvas: "+ New scene"
    └── Right Flow Agent Panel: Open session history | Agent settings | Close | Starter chips | div[role="textbox"][aria-label="What do you want to create?"] | button[aria-label="Add ingredients to the prompt box"] | button[aria-label="Start generation"]
```

## Live Findings Applied to Inspector
- Fixed `detectAuth()` to also match `<a aria-label="Google Account: ...">` and `[aria-label="Account details"]`.
- Fixed `captchaDetected` to ignore passive invisible reCAPTCHA Enterprise iframes (only flags visible challenge iframes `> 120x120 px`).
- Added `screenshotError` reporting inside `service_worker.ts` to diagnose `captureVisibleTab` returning `null`.
