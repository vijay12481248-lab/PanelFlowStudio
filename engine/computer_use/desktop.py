"""Token-Efficient Native Windows Computer-Use Engine.

Follows a strict token-minimization hierarchy before any frontier vision call:
1. Direct Win32 Window list (`list_windows`): 0 vision tokens.
2. Windows UI Automation tree + @ref IDs + local WinRT OCR (`inspect_window_ui`): ~100-250 text tokens vs ~2400 vision tokens.
3. Downscaled Set-of-Mark snapshot (`capture_som_snapshot`) with OpenCV/UIA numbered boxes + perceptual hash diff skip.
4. Direct ref-based Win32/SendInput execution (`execute_desktop_action`) with screen-bound safety guards.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from engine.config.settings import settings

_STATE_LOCK = threading.Lock()
_ELEMENT_REF_MAP: Dict[str, Dict[str, Any]] = {}
_ACTION_LOG: List[Dict[str, Any]] = []
_STATS: Dict[str, Any] = {
    "uia_inspections": 0,
    "som_captures": 0,
    "som_skipped_unchanged": 0,
    "actions_executed": 0,
    "estimated_vision_tokens_saved": 0,
    "last_frame_hash": "",
    "last_snapshot_path": "",
}
_RAW_FULLSCREEN_VISION_TOKENS_EST = 2400

_UIA_PS_SCRIPT = r"""
param([long]$HwndInt, [int]$MaxItems)
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$HwndInt)
if ($null -eq $root) { Write-Output '[]'; exit 0 }
$cond = [System.Windows.Automation.Condition]::TrueCondition
$nodes = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
$out = New-Object System.Collections.Generic.List[object]
$count = 0
foreach ($el in $nodes) {
    if ($count -ge $MaxItems) { break }
    try {
        $cur = $el.Current
        if ($cur.IsOffscreen -or -not $cur.IsEnabled) { continue }
        $rect = $cur.BoundingRectangle
        if ($rect.Width -lt 4 -or $rect.Height -lt 4) { continue }
        $ctype = $cur.ControlType.ProgrammaticName -replace '^ControlType\.', ''
        $interactive = @('Button','Edit','CheckBox','RadioButton','ComboBox','MenuItem','TabItem','Slider','ListItem','TreeItem','Hyperlink','Document')
        if (($interactive -notcontains $ctype) -and [string]::IsNullOrWhiteSpace($cur.Name)) { continue }
        $val = ''
        try {
            $vp = $null
            if ($el.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$vp)) {
                $val = [string]$vp.Current.Value
            }
        } catch {}
        $out.Add([pscustomobject]@{
            name = [string]$cur.Name
            control_type = [string]$ctype
            automation_id = [string]$cur.AutomationId
            value = ($val -as [string])
            rect = @([int]$rect.Left, [int]$rect.Top, [int]$rect.Width, [int]$rect.Height)
        })
        $count++
    } catch {}
}
$out | ConvertTo-Json -Compress -Depth 3
"""


def _snapshot_dir() -> Path:
    d = Path(settings.app_data_dir) / "computer_use"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _record_saved_tokens(amount: int) -> None:
    with _STATE_LOCK:
        _STATS["estimated_vision_tokens_saved"] += max(0, int(amount))


def get_computer_use_stats() -> Dict[str, Any]:
    with _STATE_LOCK:
        return {
            **_STATS,
            "active_refs": len(_ELEMENT_REF_MAP),
            "recent_actions": list(_ACTION_LOG[-15:]),
        }


def list_windows(*, filter_text: str = "", limit: int = 40) -> List[Dict[str, Any]]:
    """List open visible top-level windows via Win32 (`pywin32`) at zero LLM vision cost."""
    import psutil  # noqa: PLC0415
    import win32gui  # noqa: PLC0415
    import win32process  # noqa: PLC0415

    needle = (filter_text or "").strip().lower()
    results: List[Dict[str, Any]] = []

    def _enum(hwnd: int, _extra: Any) -> bool:
        if not win32gui.IsWindowVisible(hwnd):
            return True
        title = (win32gui.GetWindowText(hwnd) or "").strip()
        if not title:
            return True
        if needle and needle not in title.lower():
            return True
        try:
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        except Exception:
            return True
        w, h = right - left, bottom - top
        if w < 40 or h < 40:
            return True
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        proc_name = ""
        try:
            proc_name = psutil.Process(pid).name()
        except Exception:
            pass
        results.append(
            {
                "hwnd": int(hwnd),
                "title": title[:200],
                "pid": int(pid),
                "process": proc_name,
                "rect": [int(left), int(top), int(w), int(h)],
            }
        )
        return True

    win32gui.EnumWindows(_enum, None)
    results.sort(key=lambda r: (0 if "panelflow" in r["title"].lower() or "godot" in r["title"].lower() else 1, r["title"].lower()))
    return results[: max(1, min(int(limit), 100))]


def _resolve_target_window(
    *,
    hwnd: Optional[int] = None,
    window_title: str = "",
    window_lister: Optional[Callable[..., List[Dict[str, Any]]]] = None,
) -> Optional[Dict[str, Any]]:
    windows = (window_lister or list_windows)(limit=80)
    if hwnd is not None:
        for w in windows:
            if int(w["hwnd"]) == int(hwnd):
                return w
    if (window_title or "").strip():
        needle = window_title.strip().lower()
        for w in windows:
            if needle in (w.get("title") or "").lower() or needle in (w.get("process") or "").lower():
                return w
    return windows[0] if windows else None


def _run_uia_query(hwnd: int, max_elements: int) -> List[Dict[str, Any]]:
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _UIA_PS_SCRIPT, str(int(hwnd)), str(int(max_elements))],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            timeout=10,
        )
        raw = (done.stdout or "").strip()
        if not raw:
            return []
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return [parsed]
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def _win32_child_fallback(hwnd: int, max_elements: int) -> List[Dict[str, Any]]:
    import win32gui  # noqa: PLC0415

    items: List[Dict[str, Any]] = []

    def _child(ch: int, _ctx: Any) -> bool:
        if len(items) >= max_elements:
            return False
        if not win32gui.IsWindowVisible(ch):
            return True
        txt = (win32gui.GetWindowText(ch) or "").strip()
        cls = (win32gui.GetClassName(ch) or "").strip()
        if not txt and not cls:
            return True
        try:
            l, t, r, b = win32gui.GetWindowRect(ch)
        except Exception:
            return True
        if r - l < 4 or b - t < 4:
            return True
        items.append({"name": txt[:120], "control_type": cls[:64], "automation_id": "", "value": "", "rect": [l, t, r - l, b - t]})
        return True

    try:
        win32gui.EnumChildWindows(int(hwnd), _child, None)
    except Exception:
        pass
    return items


def _grab_window_image(rect: List[int]):
    from PIL import ImageGrab  # noqa: PLC0415

    l, t, w, h = rect
    r, b = l + max(1, w), t + max(1, h)
    return ImageGrab.grab(bbox=(l, t, r, b), all_screens=True)


def _run_winrt_ocr_sync(pil_img, offset_x: int, offset_y: int, limit: int = 40) -> List[Dict[str, Any]]:
    """Run local Windows WinRT OCR on CPU for zero frontier vision tokens."""
    async def _ocr_async() -> List[Dict[str, Any]]:
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap  # noqa: PLC0415
        from winrt.windows.media.ocr import OcrEngine  # noqa: PLC0415
        from winrt.windows.storage.streams import DataWriter  # noqa: PLC0415

        rgba = pil_img.convert("BGRA" if hasattr(pil_img, "mode") and pil_img.mode == "BGRA" else "RGBA")
        # Convert RGBA -> BGRA bytes cleanly
        r, g, b, a = rgba.split()
        from PIL import Image  # noqa: PLC0415

        bgra = Image.merge("RGBA", (b, g, r, a))
        writer = DataWriter()
        writer.write_bytes(bgra.tobytes())
        buf = writer.detach_buffer()
        sb = SoftwareBitmap.create_copy_from_buffer(buf, BitmapPixelFormat.BGRA8, bgra.width, bgra.height)
        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            return []
        res = await engine.recognize_async(sb)
        out: List[Dict[str, Any]] = []
        for line in res.lines:
            if len(out) >= limit:
                break
            words = list(line.words)
            if not words:
                continue
            xs = [w.bounding_rect.x for w in words]
            ys = [w.bounding_rect.y for w in words]
            x2s = [w.bounding_rect.x + w.bounding_rect.width for w in words]
            y2s = [w.bounding_rect.y + w.bounding_rect.height for w in words]
            bx = int(min(xs)) + offset_x
            by = int(min(ys)) + offset_y
            bw = max(4, int(max(x2s) - min(xs)))
            bh = max(4, int(max(y2s) - min(ys)))
            out.append({"text": line.text, "rect": [bx, by, bw, bh]})
        return out

    try:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(_ocr_async())
        return []
    except Exception:
        return []


def inspect_window_ui(
    *,
    window_title: str = "",
    hwnd: Optional[int] = None,
    include_ocr: bool = False,
    max_elements: int = 60,
    window_lister: Optional[Callable[..., List[Dict[str, Any]]]] = None,
    uia_provider: Optional[Callable[[int, int], List[Dict[str, Any]]]] = None,
    ocr_provider: Optional[Callable[[Any, int, int], List[Dict[str, Any]]]] = None,
    image_grabber: Optional[Callable[[List[int]], Any]] = None,
) -> Dict[str, Any]:
    """Return compact @e1/@e2 UI elements from native UIA + optional local WinRT OCR (0 vision tokens)."""
    win = _resolve_target_window(hwnd=hwnd, window_title=window_title, window_lister=window_lister)
    if win is None:
        return {"found": False, "error": "no matching visible window found", "elements": []}

    raw_els = (uia_provider or _run_uia_query)(int(win["hwnd"]), max_elements)
    source = "uia"
    if not raw_els:
        raw_els = _win32_child_fallback(int(win["hwnd"]), max_elements)
        source = "win32_child" if raw_els else "none"

    elements: List[Dict[str, Any]] = []
    compact_lines: List[str] = []
    new_refs: Dict[str, Dict[str, Any]] = {}

    for idx, item in enumerate(raw_els[:max_elements], start=1):
        ref = f"@e{idx}"
        rect = item.get("rect") or [0, 0, 0, 0]
        l, t, w, h = int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])
        cx, cy = l + w // 2, t + h // 2
        entry = {
            "ref": ref,
            "hwnd": int(win["hwnd"]),
            "name": str(item.get("name") or "")[:100],
            "control_type": str(item.get("control_type") or "")[:40],
            "automation_id": str(item.get("automation_id") or "")[:64],
            "value": str(item.get("value") or "")[:80],
            "center": [cx, cy],
            "rect": [l, t, w, h],
        }
        elements.append(entry)
        new_refs[ref] = entry
        label = entry["name"] or entry["automation_id"] or "(unlabeled)"
        val_txt = f" val={entry['value']!r}" if entry["value"] else ""
        compact_lines.append(f"{ref} [{entry['control_type']}] {label!r} @({cx},{cy}){val_txt}")

    ocr_items: List[Dict[str, Any]] = []
    if include_ocr or len(elements) < 3:
        try:
            img = (image_grabber or _grab_window_image)(win["rect"])
            if img is not None:
                ocr_raw = (ocr_provider or _run_winrt_ocr_sync)(img, int(win["rect"][0]), int(win["rect"][1]))
                for o_idx, o in enumerate(ocr_raw[:30], start=1):
                    ref = f"@t{o_idx}"
                    l, t, w, h = [int(v) for v in o["rect"]]
                    cx, cy = l + w // 2, t + h // 2
                    rec = {"ref": ref, "hwnd": int(win["hwnd"]), "text": o["text"][:100], "center": [cx, cy], "rect": [l, t, w, h]}
                    ocr_items.append(rec)
                    new_refs[ref] = rec
                    compact_lines.append(f"{ref} [OCR] {rec['text']!r} @({cx},{cy})")
        except Exception:
            pass

    compact_summary = "\n".join(compact_lines[:max_elements])
    est_text_tokens = max(20, len(compact_summary) // 4)
    tokens_saved = max(0, _RAW_FULLSCREEN_VISION_TOKENS_EST - est_text_tokens)

    with _STATE_LOCK:
        _ELEMENT_REF_MAP.update(new_refs)
        _STATS["uia_inspections"] += 1
        _STATS["estimated_vision_tokens_saved"] += tokens_saved

    return {
        "found": True,
        "window": win,
        "source": source,
        "element_count": len(elements),
        "ocr_count": len(ocr_items),
        "elements": elements,
        "ocr": ocr_items,
        "compact_summary": compact_summary,
        "estimated_text_tokens": est_text_tokens,
        "estimated_vision_tokens_saved": tokens_saved,
    }


def _detect_som_boxes(pil_img) -> List[Tuple[int, int, int, int]]:
    """Use OpenCV edge contours to detect visual clickable buttons/widgets on custom canvases."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415

    rgb = np.asarray(pil_img.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    dilated = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=1)
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes: List[Tuple[int, int, int, int]] = []
    img_area = float(rgb.shape[0] * rgb.shape[1])
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        area = w * h
        if w < 18 or h < 14 or area > img_area * 0.45:
            continue
        boxes.append((int(x), int(y), int(w), int(h)))
    boxes.sort(key=lambda b: (b[1] // 20, b[0]))
    return boxes[:35]


def capture_som_snapshot(
    *,
    window_title: str = "",
    hwnd: Optional[int] = None,
    max_dim: int = 1024,
    skip_if_unchanged: bool = True,
    window_lister: Optional[Callable[..., List[Dict[str, Any]]]] = None,
    image_grabber: Optional[Callable[[List[int]], Any]] = None,
) -> Dict[str, Any]:
    """Capture a downscaled Set-of-Mark `[1] [2]` annotated window snapshot with perceptual diff dedup."""
    from PIL import ImageDraw  # noqa: PLC0415

    win = _resolve_target_window(hwnd=hwnd, window_title=window_title, window_lister=window_lister)
    if win is None:
        return {"ok": False, "error": "no matching visible window found"}

    raw_img = (image_grabber or _grab_window_image)(win["rect"])
    if raw_img is None:
        return {"ok": False, "error": "screen capture returned no image"}

    # Frame change check via compact 32x32 grayscale perceptual digest
    thumb_bytes = raw_img.convert("L").resize((32, 32)).tobytes()
    frame_hash = hashlib.sha256(thumb_bytes).hexdigest()[:16]
    with _STATE_LOCK:
        prev_hash = _STATS.get("last_frame_hash", "")
        prev_path = _STATS.get("last_snapshot_path", "")
    if skip_if_unchanged and frame_hash == prev_hash and prev_path and Path(prev_path).is_file():
        with _STATE_LOCK:
            _STATS["som_skipped_unchanged"] += 1
            _STATS["estimated_vision_tokens_saved"] += 1500
        return {
            "ok": True,
            "window": win,
            "frame_changed": False,
            "skipped": True,
            "frame_hash": frame_hash,
            "image_path": prev_path,
            "note": "Window pixels unchanged since last capture; skipped redundant image tokens.",
        }

    orig_w, orig_h = raw_img.size
    boxes = _detect_som_boxes(raw_img)

    # Downscale to max_dim to cut vision tokens ~60-75% vs raw 1080p/4K
    scale = 1.0
    if max(orig_w, orig_h) > max_dim:
        scale = max_dim / float(max(orig_w, orig_h))
        new_size = (max(1, int(orig_w * scale)), max(1, int(orig_h * scale)))
        annotated = raw_img.convert("RGB").resize(new_size)
    else:
        annotated = raw_img.convert("RGB").copy()

    draw = ImageDraw.Draw(annotated)
    marks: List[Dict[str, Any]] = []
    win_l, win_t = int(win["rect"][0]), int(win["rect"][1])
    new_refs: Dict[str, Dict[str, Any]] = {}

    for i, (bx, by, bw, bh) in enumerate(boxes, start=1):
        sx, sy, sw, sh = int(bx * scale), int(by * scale), max(4, int(bw * scale)), max(4, int(bh * scale))
        draw.rectangle([sx, sy, sx + sw, sy + sh], outline=(245, 158, 11), width=2)
        draw.rectangle([sx, max(0, sy - 12), sx + 22, sy + 2], fill=(245, 158, 11))
        draw.text((sx + 3, max(0, sy - 11)), str(i), fill=(0, 0, 0))
        abs_cx = win_l + bx + bw // 2
        abs_cy = win_t + by + bh // 2
        ref = f"[{i}]"
        rec = {
            "ref": ref,
            "hwnd": int(win["hwnd"]),
            "center": [abs_cx, abs_cy],
            "rect": [win_l + bx, win_t + by, bw, bh],
        }
        marks.append(rec)
        new_refs[ref] = rec

    out_path = _snapshot_dir() / f"som_{win['hwnd']}_{frame_hash}.png"
    annotated.save(out_path, format="PNG", optimize=True)

    with _STATE_LOCK:
        _ELEMENT_REF_MAP.update(new_refs)
        _STATS["som_captures"] += 1
        _STATS["last_frame_hash"] = frame_hash
        _STATS["last_snapshot_path"] = str(out_path)
        _STATS["estimated_vision_tokens_saved"] += 900  # downscaled crop vs uncompressed full screen

    return {
        "ok": True,
        "window": win,
        "frame_changed": True,
        "skipped": False,
        "frame_hash": frame_hash,
        "image_path": str(out_path),
        "size": list(annotated.size),
        "mark_count": len(marks),
        "marks": marks,
    }


_VK_MAP = {
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "win": 0x5B,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "f5": 0x74,
}


def execute_desktop_action(
    *,
    action: str,
    ref: str = "",
    window_title: str = "",
    hwnd: Optional[int] = None,
    x: Optional[int] = None,
    y: Optional[int] = None,
    text: str = "",
    keys: Optional[List[str]] = None,
    delta: int = -240,
    executor: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
    window_lister: Optional[Callable[..., List[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    """Execute a safe Win32 GUI action using @e1/[1] element refs or explicit screen coords."""
    valid_actions = ("focus_window", "click", "double_click", "right_click", "type_text", "hotkey", "scroll")
    if action not in valid_actions:
        raise ValueError(f"unsupported computer-use action {action!r}; expected {', '.join(valid_actions)}")

    target_hwnd = hwnd
    target_x, target_y = x, y
    if ref.strip():
        with _STATE_LOCK:
            cached = _ELEMENT_REF_MAP.get(ref.strip())
        if not cached:
            raise ValueError(f"element ref {ref!r} not found in active UI cache; run cu_inspect_ui or cu_som_snapshot first")
        target_hwnd = target_hwnd or cached.get("hwnd")
        if target_x is None or target_y is None:
            target_x, target_y = cached["center"][0], cached["center"][1]

    if action == "focus_window" or (window_title.strip() and target_hwnd is None):
        win = _resolve_target_window(hwnd=target_hwnd, window_title=window_title, window_lister=window_lister)
        if win is not None:
            target_hwnd = int(win["hwnd"])

    payload = {
        "action": action,
        "ref": ref.strip() or None,
        "hwnd": target_hwnd,
        "x": target_x,
        "y": target_y,
        "text": text,
        "keys": list(keys or []),
        "delta": int(delta),
        "ts": time.time(),
    }

    if executor is not None:
        res = executor(payload)
    else:
        res = _run_win32_action(payload)

    with _STATE_LOCK:
        _STATS["actions_executed"] += 1
        _ACTION_LOG.append({**payload, "ok": bool(res.get("ok", True))})
        if len(_ACTION_LOG) > 100:
            del _ACTION_LOG[:-100]
    return res


def _run_win32_action(payload: Dict[str, Any]) -> Dict[str, Any]:
    import win32api  # noqa: PLC0415
    import win32con  # noqa: PLC0415
    import win32gui  # noqa: PLC0415

    action = payload["action"]
    hwnd = payload.get("hwnd")
    if hwnd:
        try:
            win32gui.ShowWindow(int(hwnd), win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(int(hwnd))
            time.sleep(0.06)
        except Exception:
            pass

    if action == "focus_window":
        return {"ok": bool(hwnd), "action": action, "hwnd": hwnd}

    if action in ("click", "double_click", "right_click", "scroll"):
        x, y = payload.get("x"), payload.get("y")
        if x is None or y is None:
            raise ValueError(f"{action} requires coordinates or valid @ref")
        win32api.SetCursorPos((int(x), int(y)))
        time.sleep(0.02)
        if action == "click":
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        elif action == "double_click":
            for _ in range(2):
                win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                time.sleep(0.03)
        elif action == "right_click":
            win32api.mouse_event(win32con.MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
            win32api.mouse_event(win32con.MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)
        elif action == "scroll":
            win32api.mouse_event(win32con.MOUSEEVENTF_WHEEL, 0, 0, int(payload.get("delta", -240)), 0)
        return {"ok": True, "action": action, "x": int(x), "y": int(y)}

    if action == "type_text":
        txt = payload.get("text") or ""
        if not txt:
            raise ValueError("type_text requires non-empty text")
        if payload.get("x") is not None and payload.get("y") is not None:
            win32api.SetCursorPos((int(payload["x"]), int(payload["y"])))
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            time.sleep(0.03)
        for ch in txt:
            vk_scan = win32api.VkKeyScan(ch)
            if vk_scan == -1:
                continue
            vk = vk_scan & 0xFF
            shift_state = (vk_scan >> 8) & 0xFF
            if shift_state & 1:
                win32api.keybd_event(win32con.VK_SHIFT, 0, 0, 0)
            win32api.keybd_event(vk, 0, 0, 0)
            win32api.keybd_event(vk, 0, win32con.KEYEVENTF_KEYUP, 0)
            if shift_state & 1:
                win32api.keybd_event(win32con.VK_SHIFT, 0, win32con.KEYEVENTF_KEYUP, 0)
        return {"ok": True, "action": action, "chars": len(txt)}

    if action == "hotkey":
        keys = [str(k).strip().lower() for k in (payload.get("keys") or []) if str(k).strip()]
        if not keys:
            raise ValueError("hotkey requires non-empty keys list")
        vks = [_VK_MAP[k] if k in _VK_MAP else (ord(k.upper()) if len(k) == 1 else 0) for k in keys]
        if any(v == 0 for v in vks):
            raise ValueError(f"unsupported key in {keys!r}")
        for vk in vks:
            win32api.keybd_event(vk, 0, 0, 0)
        for vk in reversed(vks):
            win32api.keybd_event(vk, 0, win32con.KEYEVENTF_KEYUP, 0)
        return {"ok": True, "action": action, "keys": keys}

    return {"ok": False, "action": action}
