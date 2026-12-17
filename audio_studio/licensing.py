"""Commercial-safe license allowlist enforcement (spec §2). GPL/AGPL/research-only are blocked."""
from __future__ import annotations

import re

from .errors import AudioStudioError

ALLOWED = {
    "MIT", "Apache-2.0", "BSD-3-Clause", "BSD-2-Clause", "BSD", "ISC", "CC0-1.0",
    "Stability-Community", "LGPL-2.1-only", "LGPL-3.0-only", "0BSD", "Unlicense", "MPL-2.0",
}
# Note: LGPL allowed only for separate-process/separate-library use (ffmpeg, libsndfile), never linked into proprietary code.
BLOCKED_PATTERNS = [
    r"\bGPL", r"\bAGPL", r"non-commercial", r"research[- ]only", r"CC-BY-NC", r"proprietary",
]

BLOCKED_PROJECTS = {
    "pedalboard": "GPLv3 copyleft (JUCE/VST3)",
    "audacity": "GPL-2.0/3.0 copyleft",
    "tangoflux": "non-commercial / research-only weights",
    "thinksound": "commercial use prohibited",
    "mmaudio": "pretrained weights disclaimed for commercial use",
    "hunyuanvideo-foley": "research / non-commercial only",
    "songgeneration": "research / non-commercial only",
}


def assert_license_allowed(name: str, license_id: str | None) -> None:
    """Raise LICENSE_BLOCKED if `license_id` is missing, blocked, or not on the allowlist."""
    key = (name or "").lower().strip()
    for proj, reason in BLOCKED_PROJECTS.items():
        if proj in key:
            raise AudioStudioError("LICENSE_BLOCKED", f"Project '{name}' is blocklisted: {reason}.", False,
                                   "Use an approved commercial-safe alternative from the spec §2 allowlist.")
    if not license_id or not str(license_id).strip():
        raise AudioStudioError("LICENSE_BLOCKED", f"No license declared for '{name}'.", False,
                               "Declare an SPDX license and verify it against the allowlist before use.")
    lic = str(license_id).strip()
    for pat in BLOCKED_PATTERNS:
        if re.search(pat, lic, re.IGNORECASE):
            raise AudioStudioError("LICENSE_BLOCKED", f"License '{lic}' for '{name}' matches blocklist pattern '{pat}'.", False,
                                   "Pick a MIT/Apache-2.0/BSD/ISC/CC0 alternative.")
    if lic not in ALLOWED:
        raise AudioStudioError("LICENSE_BLOCKED", f"License '{lic}' for '{name}' is not on the commercial-safe allowlist.", False,
                               f"Allowed: {sorted(ALLOWED)}")
