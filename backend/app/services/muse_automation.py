from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

from .. import db
from ..config import DEFAULT_FIRST_PROMPT, DEFAULT_SELECTORS_PATH, JOBS_DIR, SELECTORS_PATH, find_chrome_bin
from .events import bus


def load_selectors() -> dict[str, Any]:
    if not SELECTORS_PATH.exists() and DEFAULT_SELECTORS_PATH.exists():
        SELECTORS_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DEFAULT_SELECTORS_PATH, SELECTORS_PATH)
    if SELECTORS_PATH.exists():
        return json.loads(SELECTORS_PATH.read_text(encoding="utf-8"))
    if DEFAULT_SELECTORS_PATH.exists():
        return json.loads(DEFAULT_SELECTORS_PATH.read_text(encoding="utf-8"))
    return {}


def save_selectors(data: dict[str, Any]) -> dict[str, Any]:
    SELECTORS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SELECTORS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def _cdp_port_for_account(account_id: str) -> int:
    if account_id == "acc_default":
        return 19222
    h = int(hashlib.sha256(account_id.encode("utf-8")).hexdigest()[:8], 16)
    return 19223 + (h % 77)


def _is_cdp_ready_sync(port: int) -> bool:
    try:
        r = httpx.get(f"http://127.0.0.1:{port}/json/version", timeout=1.5)
        return r.status_code == 200 and "webSocketDebuggerUrl" in r.text
    except Exception:
        return False


def _find_profile_chrome_pids_sync(profile_dir: Path) -> list[dict[str, Any]]:
    needle = str(profile_dir.resolve()).replace("'", "''")
    ps = (
        f"Get-CimInstance Win32_Process -Filter \"Name = 'chrome.exe'\" | "
        f"Where-Object {{ $_.CommandLine -notmatch '--type=' -and $_.CommandLine -like '*{needle}*' }} | "
        f"Select-Object ProcessId, CommandLine | ConvertTo-Json -Compress"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=10,
    )
    raw = (proc.stdout or "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return [parsed]
        return [x for x in parsed if isinstance(x, dict)]
    except Exception:
        return []


def _graceful_release_non_cdp_profile_sync(profile_dir: Path, port: int) -> None:
    if not sys.platform.startswith("win"):
        # On macOS/Linux, avoid aggressive cross-process killing; rely on dedicated profile dir.
        return
    procs = _find_profile_chrome_pids_sync(profile_dir)
    if not procs:
        return
    need_close = [
        int(p["ProcessId"])
        for p in procs
        if f"--remote-debugging-port={port}" not in str(p.get("CommandLine") or "")
    ]
    if not need_close:
        return
    for pid in need_close:
        subprocess.run(
            ["taskkill", "/PID", str(pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    deadline = time.monotonic() + 6.0
    while time.monotonic() < deadline:
        if not _find_profile_chrome_pids_sync(profile_dir):
            break
        time.sleep(0.4)
    still = _find_profile_chrome_pids_sync(profile_dir)
    for p in still:
        subprocess.run(
            ["taskkill", "/PID", str(p["ProcessId"]), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    time.sleep(1.5)


def _ensure_cdp_chrome_sync(acc: dict[str, Any], initial_url: str | None = None) -> int:
    chrome_bin = find_chrome_bin()
    if not chrome_bin or not chrome_bin.exists():
        raise RuntimeError(
            "未检测到 Chrome / Chromium / Edge 浏览器。请安装 Google Chrome，或在环境变量 CHROME_PATH 中指定可执行文件路径。"
        )
    port = _cdp_port_for_account(acc["id"])
    if _is_cdp_ready_sync(port):
        return port

    profile_dir = Path(acc["profile_dir"]).resolve()
    profile_dir.mkdir(parents=True, exist_ok=True)
    _graceful_release_non_cdp_profile_sync(profile_dir, port)

    args = [
        str(chrome_bin),
        f"--user-data-dir={profile_dir}",
        f"--remote-debugging-port={port}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
        initial_url or acc.get("base_url") or "https://muse.ai",
    ]
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        if _is_cdp_ready_sync(port):
            return port
        time.sleep(0.3)
    raise RuntimeError(f"专用浏览器（CDP 端口 {port}）启动超时，请检查是否有残留进程占用 {profile_dir}")


async def _ensure_cdp_chrome(acc: dict[str, Any], initial_url: str | None = None) -> int:
    return await asyncio.to_thread(_ensure_cdp_chrome_sync, acc, initial_url)


def _is_real_thread_url(url: str | None) -> bool:
    if not url:
        return False
    low = url.rstrip("/").lower()
    return "/thread/" in low and not low.endswith("/thread/new")


async def _find_first_visible(page: Any, selectors: list[str], timeout_ms: int = 2500) -> Any | None:
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0 and await loc.is_visible(timeout=timeout_ms):
                return loc
        except Exception:
            continue
    return None


async def _find_first_existing(page: Any, selectors: list[str]) -> Any | None:
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0:
                return loc
        except Exception:
            continue
    return None


async def _detect_page_blocker(page: Any, cfg: dict[str, Any]) -> tuple[str | None, str | None]:
    url_low = (page.url or "").lower()
    if any(k in url_low for k in ("/login", "/signin", "/sign-in", "/auth")):
        return "logged_out", page.url

    has_prompt = await _find_first_existing(page, cfg.get("prompt_input_selectors", ["textarea"]))

    # Check active captcha iframes regardless of prompt presence
    try:
        captcha_frame_cnt = await page.locator(
            "iframe[src*='turnstile' i], iframe[src*='recaptcha' i], iframe[src*='hcaptcha' i], iframe[title*='challenge' i]"
        ).count()
        if captcha_frame_cnt > 0:
            return "captcha", "captcha_iframe"
    except Exception:
        pass

    # Only scan modal dialogs / alerts when the chat composer is already available,
    # so historical chat bubbles mentioning "额度不足" or "人机验证" never cause false positives.
    indicators = cfg.get("captcha_or_block_indicators", [])
    if has_prompt is not None:
        try:
            modal_texts = await page.evaluate(
                """() => {
                    const els = document.querySelectorAll("[role='dialog'], [role='alertdialog'], [role='alert'], .modal, [data-radix-popper-content-wrapper]");
                    return Array.from(els)
                        .filter(el => {
                            const r = el.getBoundingClientRect();
                            return r.width > 0 && r.height > 0;
                        })
                        .map(el => (el.innerText || '').trim())
                        .filter(Boolean);
                }"""
            )
            joined = "\n".join(modal_texts).lower()
            for kw in indicators:
                if kw.lower() in joined:
                    return "captcha", kw
        except Exception:
            pass
        return None, None

    try:
        text = (await page.locator("body").inner_text(timeout=4000)) or ""
    except Exception:
        return None, None
    low = text.lower()
    for kw in indicators:
        if kw.lower() in low:
            return "captcha", kw
    for kw in cfg.get("logged_out_indicators", []):
        if kw.lower() in low:
            return "logged_out", kw
    return None, None


class MuseAutomationManager:
    """Hands off ZIP + first prompt to https://muse.ai and exits immediately so user drives the rest."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()

    async def open_account_window(self, account_id: str, target_url: str | None = None) -> dict[str, Any]:
        from playwright.async_api import async_playwright

        acc = db.get_account(account_id)
        if not acc:
            raise ValueError(f"账号不存在: {account_id}")
        url = target_url or acc["base_url"] or "https://muse.ai"
        port = _cdp_port_for_account(account_id)
        already_up = await asyncio.to_thread(_is_cdp_ready_sync, port)

        if already_up:
            async with async_playwright() as p:
                browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                try:
                    ctx = browser.contexts[0] if browser.contexts else await browser.new_context()
                    page = await ctx.new_page()
                    await page.goto(url, wait_until="domcontentloaded", timeout=45000)
                    await page.bring_to_front()
                finally:
                    await browser.close()
        else:
            port = await _ensure_cdp_chrome(acc, url)

        return {
            "opened": True,
            "account_id": account_id,
            "profile_dir": str(Path(acc["profile_dir"]).resolve()),
            "cdp_port": port,
            "url": url,
            "reused": already_up,
        }

    async def probe_account_dom(self, account_id: str, target_url: str | None = None) -> dict[str, Any]:
        from playwright.async_api import async_playwright

        acc = db.get_account(account_id)
        if not acc:
            raise ValueError(f"账号不存在: {account_id}")
        cfg = load_selectors()
        url = target_url or acc["base_url"] or cfg.get("base_url", "https://muse.ai")

        async with self._lock:
            port = await _ensure_cdp_chrome(acc, url)
            async with async_playwright() as p:
                browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                page = None
                try:
                    ctx = browser.contexts[0] if browser.contexts else await browser.new_context()
                    for pg in ctx.pages:
                        if "muse.ai" in (pg.url or ""):
                            page = pg
                            break
                    if page is None:
                        page = await ctx.new_page()
                        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
                    await page.wait_for_timeout(2000)

                    blocker, matched = await _detect_page_blocker(page, cfg)
                    hits: dict[str, list[dict[str, Any]]] = {}
                    for group in (
                        "new_thread_trigger_selectors",
                        "file_input_selectors",
                        "attach_trigger_selectors",
                        "prompt_input_selectors",
                        "send_button_selectors",
                    ):
                        hits[group] = []
                        for sel in cfg.get(group, []):
                            try:
                                cnt = await page.locator(sel).count()
                                vis = False
                                if cnt > 0:
                                    try:
                                        vis = await page.locator(sel).first.is_visible(timeout=500)
                                    except Exception:
                                        vis = False
                                hits[group].append({"selector": sel, "count": cnt, "visible": vis})
                            except Exception:
                                hits[group].append({"selector": sel, "count": 0, "visible": False})

                    dom_summary = await page.evaluate(
                        """() => ({
                            title: document.title,
                            url: location.href,
                            file_inputs: document.querySelectorAll("input[type='file']").length,
                            textareas: document.querySelectorAll("textarea").length,
                            editables: document.querySelectorAll("[contenteditable='true']").length
                        })"""
                    )

                    status = "logged_out" if blocker == "logged_out" else ("blocked" if blocker == "captcha" else "ready")
                    db.update_account(account_id, {"status": status, "last_login_check": db.now_iso()})
                    return {
                        "account_id": account_id,
                        "cdp_port": port,
                        "status": status,
                        "blocker": blocker,
                        "matched_indicator": matched,
                        "dom_summary": dom_summary,
                        "selector_hits": hits,
                    }
                finally:
                    await browser.close()

    async def _save_pause(self, job_id: str, stage: str, reason: str, page: Any | None = None) -> dict[str, Any]:
        shot_path = ""
        if page is not None:
            try:
                shot = JOBS_DIR / job_id / "pending_screenshot.png"
                shot.parent.mkdir(parents=True, exist_ok=True)
                await page.screenshot(path=str(shot))
                shot_path = str(shot.resolve())
            except Exception:
                pass
        updated = db.update_job(
            job_id,
            {
                "status": "NEEDS_USER_ACTION",
                "pending_action_stage": stage,
                "pending_action_reason": reason,
                "pending_screenshot_path": shot_path,
                "last_error": reason,
            },
        )
        await bus.emit(job_id, stage, f"需要人工接管：{reason}", level="warning")
        if updated:
            await bus.emit_job_update(updated)
        return updated or {}

    async def _attach_zip_file(self, page: Any, cfg: dict[str, Any], zip_path: Path) -> bool:
        file_input = await _find_first_existing(page, cfg.get("file_input_selectors", ["input[type='file']"]))
        if file_input is not None:
            await file_input.set_input_files(str(zip_path))
            return True

        triggers = cfg.get("attach_trigger_selectors", [])
        if triggers:
            trig = await _find_first_visible(page, triggers, timeout_ms=2500)
            if trig is not None:
                try:
                    async with page.expect_file_chooser(timeout=6000) as fc_info:
                        await trig.click()
                    fc = await fc_info.value
                    await fc.set_files(str(zip_path))
                    return True
                except Exception:
                    await asyncio.sleep(0.8)
                    file_input = await _find_first_existing(page, cfg.get("file_input_selectors", ["input[type='file']"]))
                    if file_input is not None:
                        await file_input.set_input_files(str(zip_path))
                        return True
        return False

    async def _send_message(self, page: Any, cfg: dict[str, Any], text: str) -> None:
        inp = await _find_first_visible(
            page, cfg.get("prompt_input_selectors", ["textarea", "[contenteditable='true']"]), timeout_ms=5000
        )
        if inp is None:
            raise RuntimeError("未找到 Muse 对话输入框，请在“账号与设置”中探测校准 prompt_input_selectors")
        await inp.click()
        tag = await inp.evaluate("el => el.tagName.toLowerCase()")
        if tag in ("textarea", "input"):
            await inp.fill(text)
        else:
            await page.keyboard.press("Control+A")
            await page.keyboard.type(text, delay=4)
        await asyncio.sleep(0.5)

        btn = await _find_first_visible(page, cfg.get("send_button_selectors", ["button[type='submit']"]), timeout_ms=2500)
        if btn is not None:
            # Wait briefly if the send button is temporarily disabled while ZIP attachment finishes uploading
            for _ in range(30):
                try:
                    disabled = await btn.is_disabled(timeout=500)
                    if not disabled:
                        break
                except Exception:
                    break
                await asyncio.sleep(0.5)
            await btn.click()
        else:
            await page.keyboard.press("Enter")

    async def send_zip_to_muse(self, job_id: str) -> dict[str, Any]:
        """Open a new Muse side-chat, upload handoff.zip, send the first prompt, record URL, and finish."""
        from playwright.async_api import async_playwright

        job = db.get_job(job_id)
        if not job:
            raise ValueError(f"任务不存在: {job_id}")
        raw_zip = (job.get("zip_path") or "").strip()
        zip_path = Path(raw_zip) if raw_zip else None
        if not zip_path or not zip_path.is_file():
            raise ValueError("交接 ZIP 不存在，请先完成打包")

        acc = db.get_account(job["muse_account_id"]) if job.get("muse_account_id") else db.get_default_account()
        if not acc:
            return await self._save_pause(job_id, "UPLOADING_MUSE", "尚未配置任何 Muse 账号，请在“账号与设置”新增并登录")

        cfg = load_selectors()
        target_url = acc["base_url"] or cfg.get("new_thread_url", "https://muse.ai")

        updated = db.update_job(
            job_id,
            {"status": "UPLOADING_MUSE", "muse_account_id": acc["id"], "last_error": "", "pending_action_reason": ""},
        )
        if updated:
            await bus.emit_job_update(updated)
        await bus.emit(job_id, "UPLOADING_MUSE", f"使用账号「{acc['name']}」打开 {target_url}")

        async with self._lock:
            port = await _ensure_cdp_chrome(acc, target_url)
            async with async_playwright() as p:
                browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                try:
                    ctx = browser.contexts[0] if browser.contexts else await browser.new_context()
                    page = await ctx.new_page()
                    await page.goto(target_url, wait_until="domcontentloaded", timeout=45000)
                    await page.bring_to_front()
                    await asyncio.sleep(3)

                    blocker, kw = await _detect_page_blocker(page, cfg)
                    if blocker == "logged_out":
                        db.update_account(acc["id"], {"status": "logged_out", "last_login_check": db.now_iso()})
                        return await self._save_pause(
                            job_id,
                            "UPLOADING_MUSE",
                            f"账号「{acc['name']}」尚未登录 Muse（命中：{kw}）。请在已打开的 Chrome 窗口完成登录后点击继续。",
                            page,
                        )
                    if blocker == "captcha":
                        return await self._save_pause(
                            job_id,
                            "UPLOADING_MUSE",
                            f"Muse 页面出现验证或额度提示（命中：{kw}），请人工处理后点继续。",
                            page,
                        )

                    new_btns = cfg.get("new_thread_trigger_selectors", [])
                    if new_btns:
                        nt = await _find_first_visible(page, new_btns, timeout_ms=3000)
                        if nt is not None:
                            await bus.emit(job_id, "UPLOADING_MUSE", "正在新建 Muse 旁聊会话…")
                            await nt.click()
                            await asyncio.sleep(2.0)

                    await bus.emit(job_id, "UPLOADING_MUSE", f"正在上传交接包 {zip_path.name}…")
                    attached = await self._attach_zip_file(page, cfg, zip_path)
                    if not attached:
                        return await self._save_pause(
                            job_id,
                            "UPLOADING_MUSE",
                            "未找到 Muse 文件上传控件或附件触发按钮，请点“探测 DOM”校准 muse_selectors.json。",
                            page,
                        )
                    await asyncio.sleep(4)

                    prompt = job.get("muse_prompt") or DEFAULT_FIRST_PROMPT
                    await self._send_message(page, cfg, prompt)
                    await bus.emit(job_id, "UPLOADING_MUSE", "已发送 ZIP 与首轮提示词，等待生成会话地址…")

                    for _ in range(15):
                        await asyncio.sleep(1.0)
                        if _is_real_thread_url(page.url):
                            break

                    thread_url = page.url
                    updated = db.update_job(
                        job_id,
                        {
                            "status": "SENT_TO_MUSE",
                            "muse_thread_url": thread_url,
                            "pending_action_reason": "",
                            "pending_screenshot_path": "",
                            "last_error": "",
                        },
                    )
                    await bus.emit(
                        job_id,
                        "SENT_TO_MUSE",
                        f"交接包与提示词已发给 Muse，后续请在 Muse 页面手动跟进：{thread_url}",
                    )
                    if updated:
                        await bus.emit_job_update(updated)
                    return updated or {}
                finally:
                    # Disconnect CDP only; keep the Chrome window open for manual follow-up.
                    await browser.close()


muse_manager = MuseAutomationManager()
