"""Shared persistent chat, 3-tier memory capsule, and Git-portable sync layer."""

from engine.memory.capsule import (
    CompiledPrompt,
    apply_state_delta,
    compile_prompt_for_provider,
    extract_state_delta,
)
from engine.memory.distiller import distill_thread_capsule
from engine.memory.models import (
    ChatCapsuleRecord,
    ChatProviderCursorRecord,
    ChatThreadRecord,
    ChatTurnRecord,
    ProjectDecisionRecord,
)
from engine.memory.orchestrator import (
    ChatOrchestrator,
    ProviderCallResult,
)
from engine.memory.portable_sync import (
    default_portable_dir,
    export_portable_snapshot,
    import_portable_snapshot,
)
from engine.memory.store import (
    append_turn,
    clear_provider_cooldown,
    create_thread,
    delete_thread,
    ensure_memory_tables,
    get_capsule,
    get_provider_cursor,
    get_thread,
    list_decisions,
    list_thread_cursors,
    list_threads,
    list_turns,
    mark_provider_url_changed,
    record_decision,
    reset_provider_cooldown_global,
    search_turns_fts,
    set_provider_cooldown,
    update_provider_cursor,
    update_thread,
    upsert_capsule,
)

__all__ = [
    "ChatCapsuleRecord",
    "ChatProviderCursorRecord",
    "ChatThreadRecord",
    "ChatTurnRecord",
    "ProjectDecisionRecord",
    "append_turn",
    "clear_provider_cooldown",
    "create_thread",
    "default_portable_dir",
    "ensure_memory_tables",
    "export_portable_snapshot",
    "get_capsule",
    "get_provider_cursor",
    "get_thread",
    "import_portable_snapshot",
    "list_decisions",
    "list_threads",
    "list_turns",
    "mark_provider_url_changed",
    "record_decision",
    "search_turns_fts",
    "set_provider_cooldown",
    "update_provider_cursor",
    "upsert_capsule",
]
