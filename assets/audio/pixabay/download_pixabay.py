"""Download the Pixabay game-audio pack curated via browser (2026-12-12).

Sources: https://pixabay.com/sound-effects/ and https://pixabay.com/music/
License: Pixabay Content License (free commercial use, no attribution required,
no standalone resale) - https://pixabay.com/service/license-summary/
Each file's official Pixabay download URL is embedded below.
Run from repo root: .venv\\Scripts\\python.exe assets\\audio\\pixabay\\download_pixabay.py
"""
import hashlib
import json
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
LICENSE_URL = "https://pixabay.com/service/license-summary/"

# use_name, kind (sfx/music), title, author, page, contentUrl, duration(iso8601), ai_generated, content_id_registered
ITEMS = [
    ("ui_confirm", "sfx", "Game UI Confirm Selection Sound #2", "Vadim_Makes_Sound",
     "https://pixabay.com/sound-effects/technology-game-ui-confirm-selection-sound-2-547852/",
     "https://cdn.pixabay.com/download/audio/2026/06/07/audio_46e791fc75.mp3?filename=vadim_makes_sound-game-ui-confirm-selection-sound-2-547852.mp3",
     "PT1S", True, None),
    ("ui_move", "sfx", "UI Move", "LitUpSubway",
     "https://pixabay.com/sound-effects/film-special-effects-ui-move-518617/",
     "https://cdn.pixabay.com/download/audio/2026/04/12/audio_375e40d589.mp3?filename=litupsubway-ui-move-518617.mp3",
     None, False, None),
    ("ui_close", "sfx", "Game UI Close Inventory - Menu Interface Button Click", "TommasoMotteran",
     "https://pixabay.com/sound-effects/film-special-effects-game-ui-close-inventory-menu-interface-button-click-643328/",
     "https://cdn.pixabay.com/download/audio/2026/11/28/audio_bc731e5ac4.mp3?filename=tommasomotteran-game-ui-close-inventory-menu-interface-button-click-643328.mp3",
     "PT1S", False, None),
    ("coin_pickup", "sfx", "Coin Collect (3)", "Yodguard",
     "https://pixabay.com/sound-effects/film-special-effects-coin-collect-3-540190/",
     "https://cdn.pixabay.com/download/audio/2026/05/24/audio_98942bdcaa.mp3?filename=yodguard-coin-collect-3-540190.mp3",
     "PT2S", True, None),
    ("jump", "sfx", "Video Game Jump Soundeffect", "freesound_community",
     "https://pixabay.com/sound-effects/film-special-effects-video-game-jump-soundeffect-37532/",
     "https://cdn.pixabay.com/download/audio/2022/03/10/audio_1bbe052f07.mp3?filename=freesound_community-video-game-jump-soundeffect-37532.mp3",
     None, False, None),
    ("hurt", "sfx", "8-Bit Hurt", "Chisper",
     "https://pixabay.com/sound-effects/film-special-effects-8-bit-hurt-634753/",
     "https://cdn.pixabay.com/download/audio/2026/11/10/audio_259bf9ef98.mp3?filename=chisper-8-bit-hurt-634753.mp3",
     None, True, None),
    ("sword_swing", "sfx", "Sword Slash and Swing", "DavidDumaisAudio",
     "https://pixabay.com/sound-effects/film-special-effects-sword-slash-and-swing-185432/",
     "https://cdn.pixabay.com/download/audio/2024/01/11/audio_f5a8065509.mp3?filename=daviddumaisaudio-sword-slash-and-swing-185432.mp3",
     "PT2S", False, None),
    ("explosion", "sfx", "Cartoon Explosion", "Universfield",
     "https://pixabay.com/sound-effects/film-special-effects-cartoon-explosion-567193/",
     "https://cdn.pixabay.com/download/audio/2026/07/14/audio_7f15fed5cc.mp3?filename=universfield-cartoon-explosion-567193.mp3",
     "PT1S", False, None),
    ("powerup_levelup", "sfx", "Level Up 05", "Universfield",
     "https://pixabay.com/sound-effects/film-special-effects-level-up-05-326133/",
     "https://cdn.pixabay.com/download/audio/2025/04/11/audio_3933ad0008.mp3?filename=universfield-level-up-05-326133.mp3",
     "PT1S", False, None),
    ("level_complete", "sfx", "Level Complete", "Universfield",
     "https://pixabay.com/sound-effects/film-special-effects-level-complete-143022/",
     "https://cdn.pixabay.com/download/audio/2023/03/18/audio_9b98a3c314.mp3?filename=universfield-level-complete-143022.mp3",
     "PT2S", False, None),
    ("magic_spell", "sfx", "Magic Spell", "Universfield",
     "https://pixabay.com/sound-effects/film-special-effects-magic-spell-278824/",
     "https://cdn.pixabay.com/download/audio/2024/12/20/audio_d3efed8c6c.mp3?filename=universfield-magic-spell-278824.mp3",
     "PT6S", False, None),
    ("bgm_chiptune_loop", "music", "Chill/Calming Chiptune Loop", "Reganati",
     "https://pixabay.com/music/electronic-chillcalming-chiptune-loop-527182/",
     "https://cdn.pixabay.com/download/audio/2026/05/07/audio_a01a445eef.mp3?filename=reganati-chillcalming-chiptune-loop-527182.mp3",
     "PT1M17S", False, None),
    ("bgm_adventure_loop", "music", "Adventure Game Loop - Fun and Uplifting Background Music", "Cyberwave-Orchestra",
     "https://pixabay.com/music/upbeat-adventure-game-loop-fun-and-uplifting-background-music-247664/",
     "https://cdn.pixabay.com/download/audio/2024/10/06/audio_23d86a953f.mp3?filename=cyberwave-orchestra-adventure-game-loop-fun-and-uplifting-background-music-247664.mp3",
     "PT1M45S", False, True),
    ("bgm_fantasy_loop", "music", "DnD (Acoustic) Loop", "Ebunny",
     "https://pixabay.com/music/celtic-dnd-acoustic-loop-622875/",
     "https://cdn.pixabay.com/download/audio/2026/10/19/audio_dc8b4da6a6.mp3?filename=ebunny-dnd-acoustic-loop-622875.mp3",
     "PT1M44S", False, True),
    ("bgm_ambient_loop", "music", "Ambient Indie Folk Loop", "fugu_vibes",
     "https://pixabay.com/music/folk-ambient-indie-folk-loop-638676/",
     "https://cdn.pixabay.com/download/audio/2026/11/18/audio_711440a1ec.mp3?filename=fugu_vibes-ambient-indie-folk-loop-638676.mp3",
     "PT32S", False, True),
    ("bgm_menu_puzzle_loop", "music", "Puzzle Game Loop - Bright Casual Video Game Music", "Cyberwave-Orchestra",
     "https://pixabay.com/music/main-title-puzzle-game-loop-bright-casual-video-game-music-249201/",
     "https://cdn.pixabay.com/download/audio/2024/10/10/audio_2290aa59a9.mp3?filename=cyberwave-orchestra-puzzle-game-loop-bright-casual-video-game-music-249201.mp3",
     "PT1M14S", False, True),
]


def is_mp3(data: bytes) -> bool:
    return data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0)


def main() -> None:
    manifest = []
    for use_name, kind, title, author, page, url, duration, ai_gen, cid in ITEMS:
        filename = url.split("filename=", 1)[1]
        dest = BASE / kind / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not (dest.exists() and dest.stat().st_size > 0):
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
            if not is_mp3(data):
                raise RuntimeError(f"not mp3: {filename} first3={data[:10]!r}")
            dest.write_bytes(data)
        data = dest.read_bytes()
        assert is_mp3(data), filename
        manifest.append({
            "use_name": use_name, "kind": kind, "file": f"{kind}/{filename}",
            "title": title, "author": author, "source_page": page,
            "download_url": url, "pixabay_id": page.rstrip("/").rsplit("-", 1)[-1],
            "duration_iso8601": duration, "ai_generated": ai_gen,
            "content_id_registered": cid, "license": LICENSE_URL,
            "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
        })
        print(f"OK {kind}/{filename} {len(data)} bytes")
    out = BASE / "manifest.json"
    out.write_text(json.dumps({"source": "Pixabay", "license": LICENSE_URL, "items": manifest}, indent=2), encoding="utf-8")
    print(f"manifest -> {out}")
    print(f"total bytes: {sum(m['bytes'] for m in manifest)}")


if __name__ == "__main__":
    main()
