# Google Account Capability Matrix

> **Security Mandate:** Never store passwords, cookies, OAuth tokens, or session keys here or in `flow_knowledge_base.json`. `update_account_capability()` enforces secret-key stripping automatically.

## Live Auto-Discovered Profiles (Snapshot: 2026-12-28)
| Profile ID | Source | Extension Active | Open YouTube Channel IDs | Google Flow Open | Tier / Trial Status | Video Access | Image Access | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `prof_1c7b2b3b` | Auto-ID (`chrome.storage.local`) | `true` | *(none open during sync)* | `true` | **Authenticated** (11+ existing Flow projects; user reports Jio Pro trial; live credit readout pending inside `Account details`) | Flow UI present (`Create Video` / `New scene` / Agent) | Flow UI present (`Nano Banana 3` / `Edit Image`) | Verified `snap_e6e44bd997` & `snap_9b8cb6aa55` |
| `prof_65f22e7d` | Auto-ID (`chrome.storage.local`) | `true` | `UCUdv7ZYGiJNgDTNS-tOa_pg` | `true` | **Authenticated** (user reports Jio Pro trial; live credit readout pending inside `Account details`) | Flow UI present (`Create Video`, `Animate Image`) | Flow UI present (`Create Image`, `Edit Image`, `Create Character`) | Verified `snap_69ea23e021` (auto-mapped `UCUdv7ZYGiJNgDTNS-tOa_pg`) |
| *(3rd Jio Pro profile)* | Not yet connected | `false` | — | — | **Pending connection** | Pending connection | Pending connection | Install/reload extension in 3rd Chrome profile |

## Strict Multi-Account Compliance Rules
- Never bypass Google authentication, CAPTCHAs, or security prompts.
- Never rotate accounts to evade rate limits or terms of service.
- Per-profile cooldowns isolate rate limits cleanly: if one account hits quota, pause that account until reset while routing *separate* channel workloads strictly within authorized entitlements.
- Verify regional availability, credit balance, and trial expiration date on each account individually after live `INSPECT_PAGE_STATE`.
