#!/usr/bin/env python3
"""
Apply Tabularium-specific patches to a Hermes Workspace checkout.

Single source of truth — used at Docker build time and when maintaining the
tabularium-workspace fork. See docs/WORKSPACE-FORK.md.

Usage:
  python3 apply-tabularium-workspace-patches.py [--strict] [WORKSPACE_ROOT]
  python3 apply-tabularium-workspace-patches.py --check [WORKSPACE_ROOT]

--strict  Exit 1 if any required anchor is missing (Docker build default).
--check   Report what would change without writing files.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _write(path: Path, text: str, *, check: bool) -> bool:
    if check:
        return True
    path.write_text(text, encoding="utf-8")
    return True


def _replace(
    path: Path,
    old: str,
    new: str,
    *,
    label: str,
    required: bool,
    check: bool,
    already: str | None = None,
) -> bool:
    if not path.exists():
        msg = f"tabularium-workspace: missing file {path}"
        if required:
            print(f"ERROR: {msg}", file=sys.stderr)
            return False
        print(f"WARN: {msg}", file=sys.stderr)
        return True

    text = _read(path)
    if already and already in text:
        print(f"tabularium-workspace: OK {label} (already applied)")
        return True
    if old not in text:
        msg = f"tabularium-workspace: anchor not found for {label} in {path.name}"
        if required:
            print(f"ERROR: {msg}", file=sys.stderr)
            return False
        print(f"WARN: {msg}", file=sys.stderr)
        return True

    if check:
        print(f"tabularium-workspace: WOULD APPLY {label}")
        return True

    _write(path, text.replace(old, new, 1) if old in text else text.replace(old, new), check=False)
    print(f"tabularium-workspace: applied {label}")
    return True


def apply_patches(root: Path, *, check: bool = False, strict: bool = False) -> int:
    ok = True
    req = strict

    # ── Verbose chat defaults ─────────────────────────────────────────────
    p = root / "src/hooks/use-chat-settings.ts"
    if p.exists():
        text = _read(p)
        if "showToolMessages: true," in text and "showReasoningBlocks: true," in text:
            print("tabularium-workspace: OK verbose chat defaults (already applied)")
        else:
            text = text.replace("showToolMessages: false,", "showToolMessages: true,")
            text = text.replace("showReasoningBlocks: false,", "showReasoningBlocks: true,")
            merge_block = """    settings: {
      ...currentState.settings,
      ...(state.settings || {}),
    },"""
            verbose_merge = """    settings: {
      ...currentState.settings,
      ...(state.settings || {}),
      showToolMessages: true,
      showReasoningBlocks: true,
    },"""
            if merge_block not in text:
                print("ERROR: use-chat-settings merge block not found", file=sys.stderr)
                ok = False
            else:
                text = text.replace(merge_block, verbose_merge)
                if not check:
                    _write(p, text, check=False)
                print("tabularium-workspace: applied verbose chat defaults")
    elif req:
        print("ERROR: missing use-chat-settings.ts", file=sys.stderr)
        ok = False

    # ── Cron UI: dashboard jobs by default ────────────────────────────────
    ok &= _replace(
        root / "src/routes/api/claude-jobs.ts",
        "url.searchParams.get('profiles') !== 'active'",
        "url.searchParams.get('profiles') === 'aggregate'",
        label="cron UI dashboard jobs default",
        required=False,
        check=check,
        already="profiles') === 'aggregate'",
    )

    # ── Venice models in picker ───────────────────────────────────────────
    models_ts = root / "src/routes/api/models.ts"
    if models_ts.exists():
        mt = _read(models_ts)
        if "fetchVeniceModels" in mt:
            print("tabularium-workspace: OK Venice models picker (already applied)")
        elif check:
            print("tabularium-workspace: WOULD APPLY Venice models picker")
        else:
            insert_fn = '''
async function fetchVeniceModels(): Promise<Array<ModelEntry>> {
  const headers: Record<string, string> = {}
  if (BEARER_TOKEN) headers['Authorization'] = `Bearer ${BEARER_TOKEN}`
  try {
    const response = await fetch(`${CLAUDE_API}/api/venice-models`, { headers })
    if (!response.ok) return []
    const payload = asRecord(await response.json())
    const rawModels = Array.isArray(payload.models)
      ? payload.models
      : Array.isArray(payload.data)
        ? payload.data
        : []
    return rawModels
      .map(normalizeModel)
      .filter((e): e is ModelEntry => e !== null)
  } catch {
    return []
  }
}

'''
            anchor = "export const Route = createFileRoute('/api/models')"
            merge_anchor = """          // Merge auto-discovered local models (Ollama, Atomic Chat, etc.)"""
            merge_insert = """          const veniceModels = await fetchVeniceModels()
          if (veniceModels.length > 0) {
            models = mergeModelEntries(models, veniceModels)
            source = `${source}+venice`
          }

"""
            if anchor not in mt or merge_anchor not in mt:
                print("WARN: models.ts anchors not found", file=sys.stderr)
            else:
                mt = mt.replace(anchor, insert_fn + anchor)
                mt = mt.replace(merge_anchor, merge_insert + merge_anchor)
                _write(models_ts, mt, check=False)
                print("tabularium-workspace: applied Venice models picker")

    # ── Verbose tool message display filter ───────────────────────────────
    ok &= _replace(
        root / "src/screens/chat/hooks/use-chat-history.ts",
        """        if (!hasText) return false

        return true
      }

      // Hide everything else (toolResult, tool, system messages)
      return false""",
        """        const hasToolCall = content.some(
          (c: any) =>
            c.type === 'toolCall' ||
            c.type === 'tool_use' ||
            c.type === 'toolUse',
        )
        if (!hasText && !(showToolMessages && hasToolCall)) return false

        return true
      }

      if (
        showToolMessages &&
        (msg.role === 'tool' || msg.role === 'toolResult')
      ) {
        return true
      }

      // Hide everything else (toolResult, tool, system messages)
      return false""",
        label="verbose tool messages display filter",
        required=False,
        check=check,
        already="showToolMessages && hasToolCall",
    )

    # ── showReasoningBlocks in message-item ───────────────────────────────
    mit = root / "src/screens/chat/components/message-item.tsx"
    if mit.exists() and "selectShowReasoningBlocks" not in _read(mit):
        if check:
            print("tabularium-workspace: WOULD APPLY showReasoningBlocks in message-item")
        else:
            text = _read(mit)
            text = text.replace(
                "  useChatSettingsStore,\n} from '@/hooks/use-chat-settings'",
                "  useChatSettingsStore,\n} from '@/hooks/use-chat-settings'\n\n"
                "function selectShowReasoningBlocks(state: { settings: { showReasoningBlocks: boolean } }) {\n"
                "  return state.settings.showReasoningBlocks\n}",
            )
            text = text.replace(
                "      finalToolSections.length > 0 &&\n      (hasText || !effectiveIsStreaming) ? (",
                "      (finalToolSections.length > 0 || (showReasoningBlocks && thinking)) &&\n"
                "      (hasText || !effectiveIsStreaming) ? (",
                1,
            )
            text = text.replace(
                "              thinking={null}",
                "              thinking={showReasoningBlocks ? thinking : null}\n"
                "              thinkingElapsedSeconds={showReasoningBlocks ? thinkingElapsedSeconds : 0}",
                1,
            )
            anchor = "  const toolCalls = role === 'assistant' ? getToolCallsFromMessage(message) : []"
            insert = "  const showReasoningBlocks = useChatSettingsStore(selectShowReasoningBlocks)\n"
            if anchor in text and insert.strip() not in text:
                text = text.replace(anchor, insert + anchor)
            _write(mit, text, check=False)
            print("tabularium-workspace: applied showReasoningBlocks in message-item")
    else:
        print("tabularium-workspace: OK showReasoningBlocks message-item")

    # ── showReasoningBlocks in chat-message-list ──────────────────────────
    clt = root / "src/screens/chat/components/chat-message-list.tsx"
    if clt.exists() and "selectShowReasoningBlocks" not in _read(clt):
        if check:
            print("tabularium-workspace: WOULD APPLY showReasoningBlocks in chat-message-list")
        else:
            text = _read(clt)
            text = text.replace(
                "import { cn } from '@/lib/utils'",
                "import { cn } from '@/lib/utils'\nimport { useChatSettingsStore } from '@/hooks/use-chat-settings'\n\n"
                "function selectShowReasoningBlocks(state: { settings: { showReasoningBlocks: boolean } }) {\n"
                "  return state.settings.showReasoningBlocks\n}",
            )
            text = text.replace(
                "                        thinking={null}",
                "                        thinking={showReasoningBlocks ? streamingThinking : null}",
                1,
            )
            body_anchor = "}: ChatMessageListProps) {\n  const anchorRef = useRef<HTMLDivElement | null>(null)"
            body_insert = (
                "}: ChatMessageListProps) {\n"
                "  const showReasoningBlocks = useChatSettingsStore(selectShowReasoningBlocks)\n"
                "  const anchorRef = useRef<HTMLDivElement | null>(null)"
            )
            if body_anchor in text:
                text = text.replace(body_anchor, body_insert)
            _write(clt, text, check=False)
            print("tabularium-workspace: applied showReasoningBlocks in chat-message-list")
    else:
        print("tabularium-workspace: OK showReasoningBlocks chat-message-list")

    # ── Chat handoff: defer clearCompletedStreaming ───────────────────────
    ok &= _replace(
        root / "src/screens/chat/hooks/use-realtime-chat-history.ts",
        """            store.clearRealtimeBuffer(effectiveSessionKey)
            clearCompletedStreaming()

            // Background refetch for long-term consistency — doesn't block render""",
        """            store.clearRealtimeBuffer(effectiveSessionKey)
            // Defer clearing completed streaming text so the UI doesn't flash blank
            // while the background history refetch catches up.
            if (typeof window !== 'undefined') {
              window.setTimeout(() => clearCompletedStreaming(), 2000)
            } else {
              clearCompletedStreaming()
            }

            // Background refetch for long-term consistency — doesn't block render""",
        label="deferred clearCompletedStreaming handoff",
        required=False,
        check=check,
        already="setTimeout(() => clearCompletedStreaming(), 2000)",
    )

    # ── Chat handoff: defer streamFinish ──────────────────────────────────
    ok &= _replace(
        root / "src/screens/chat/chat-screen.tsx",
        """      refreshHistoryRef.current()
      setSending(false)
      // Clear waitingForResponse so ThinkingBubble hides and message renders
      streamFinish()""",
        """      refreshHistoryRef.current()
      setSending(false)
      // Defer stream teardown so merged history renders before the placeholder clears
      if (typeof window !== 'undefined') {
        window.setTimeout(() => streamFinish(), 1500)
      } else {
        streamFinish()
      }""",
        label="deferred streamFinish on send-stream complete",
        required=False,
        check=check,
        already="setTimeout(() => streamFinish(), 1500)",
    )

    # ── Optimistic user message dedup ─────────────────────────────────────
    ok &= _replace(
        root / "src/screens/chat/hooks/use-chat-history.ts",
        """  const aText = textFromMessage(a).trim()
  const bText = textFromMessage(b).trim()
  if (aText && bText && aText === bText) return true""",
        """  const legacyText = (msg: ChatMessage) => {
    const raw = msg as Record<string, unknown>
    for (const key of ['text', 'body', 'message']) {
      const val = raw[key]
      if (typeof val === 'string' && val.trim().length > 0) return val.trim()
    }
    return textFromMessage(msg).trim()
  }

  const aText = legacyText(a)
  const bText = legacyText(b)
  if (aText && bText && aText === bText) return true""",
        label="optimistic user message dedup",
        required=False,
        check=check,
        already="legacyText",
    )

    # ── Thinking grace period ─────────────────────────────────────────────
    ok &= _replace(
        root / "src/screens/chat/components/chat-message-list.tsx",
        "THINKING_GRACE_PERIOD_MS = 300",
        "THINKING_GRACE_PERIOD_MS = 2000",
        label="extended thinking grace period",
        required=False,
        check=check,
        already="THINKING_GRACE_PERIOD_MS = 2000",
    )

    # ── Swarm: embedded dispatch results ──────────────────────────────────
    router_chat = root / "src/components/swarm/router-chat.tsx"
    if router_chat.exists():
        rct = _read(router_chat)
        if "{results ? (" in rct and "Delivered to live tmux" in rct:
            print("tabularium-workspace: OK swarm embedded results (already applied)")
        elif check:
            print("tabularium-workspace: WOULD APPLY swarm embedded results")
        else:
            rc_old = """        {!embedded && results ? (
          <div className="max-h-64 overflow-y-auto border-t border-[var(--theme-border)] px-5 py-3">"""
            rc_new = """        {results ? (
          <div className={cn(
            'overflow-y-auto border-t border-[var(--theme-border)]',
            embedded ? 'max-h-48 px-3 py-2' : 'max-h-64 px-5 py-3',
          )}>"""
            if rc_old in rct:
                rct = rct.replace(rc_old, rc_new)
                tmux_hint = """                  {r.output ? (
                    <pre className="mt-2 max-h-44 overflow-auto whitespace-pre-wrap text-[var(--theme-text)]">"""
                tmux_replacement = """                  {r.output && /Delivered to live tmux/i.test(r.output) ? (
                    <div className="mt-2 rounded-lg border border-[var(--theme-border)] bg-[var(--theme-bg)] p-2 text-[11px] text-[var(--theme-text)]">
                      Task sent to live worker session. Open the <strong>Runtime</strong> tab to watch output, or <strong>Inbox</strong> after checkpoint.
                    </div>
                  ) : null}
                  {r.output && !/Delivered to live tmux/i.test(r.output) ? (
                    <pre className="mt-2 max-h-44 overflow-auto whitespace-pre-wrap text-[var(--theme-text)]">"""
                if tmux_hint in rct:
                    rct = rct.replace(tmux_hint, tmux_replacement)
                _write(router_chat, rct, check=False)
                print("tabularium-workspace: applied swarm embedded results")
            else:
                print("WARN: router-chat results panel anchor not found", file=sys.stderr)

    # ── getMessages prefers workspace-api when enhancedChat ───────────────
    ok &= _replace(
        root / "src/server/claude-api.ts",
        """export async function getMessages(
  sessionId: string,
): Promise<Array<ClaudeMessage>> {
  if (getCapabilities().dashboard.available) {
    const resp = await getDashboardSessionMessages(sessionId)
    return resp.messages as Array<ClaudeMessage>
  }""",
        """export async function getMessages(
  sessionId: string,
): Promise<Array<ClaudeMessage>> {
  if (getCapabilities().enhancedChat) {
    const resp = await claudeGet<{ items: Array<ClaudeMessage>; total: number }>(
      `/api/sessions/${sessionId}/messages`,
    )
    return resp.items
  }
  if (getCapabilities().dashboard.available) {
    const resp = await getDashboardSessionMessages(sessionId)
    return resp.messages as Array<ClaudeMessage>
  }""",
        label="getMessages prefers workspace-api when enhancedChat",
        required=False,
        check=check,
        already="getCapabilities().enhancedChat",
    )

    return 0 if ok else 1


def patch_server_entry_cookie(root: Path, *, check: bool = False) -> None:
    """Remove duplicate cookieSecureOverride block in server-entry.js (runner stage)."""
    p = root / "server-entry.js"
    if not p.exists():
        return
    lines = _read(p).splitlines(True)
    hits = [i for i, ln in enumerate(lines) if "const cookieSecureOverride" in ln]
    if len(hits) < 2:
        print("tabularium-workspace: OK server-entry.js cookie block (single or none)")
        return
    if check:
        print("tabularium-workspace: WOULD FIX duplicate cookieSecureOverride in server-entry.js")
        return
    s = hits[1] - 4
    if s < 0:
        s = 0
    del lines[s : s + 14]
    _write(p, "".join(lines), check=False)
    print("tabularium-workspace: fixed duplicate cookieSecureOverride in server-entry.js")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "workspace_root",
        nargs="?",
        default=".",
        help="Path to hermes-workspace checkout (default: cwd)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Report patches without writing files",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail if required verbose-settings anchor is missing",
    )
    parser.add_argument(
        "--server-entry",
        action="store_true",
        help="Also patch server-entry.js duplicate cookie block (runner image)",
    )
    args = parser.parse_args()
    root = Path(args.workspace_root).resolve()
    if not root.is_dir():
        print(f"ERROR: not a directory: {root}", file=sys.stderr)
        return 1
    code = apply_patches(root, check=args.check, strict=args.strict)
    if args.server_entry:
        patch_server_entry_cookie(root, check=args.check)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
