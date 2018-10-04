# Production: file-based persistence

The journal system ships with two backends: `FileJournal` for production use with persistent append-only JSONL files, and `InMemoryJournal` for testing and development.

```python
from promptise.runtime.journal import FileJournal, InMemoryJournal, JournalEntry

# Journal Backends
journal = FileJournal(base_path="my-process")

# Testing: in-memory, no persistence
journal = InMemoryJournal()

# FileJournal
await journal.append(JournalEntry(
    process_id=".promptise/journal",
    entry_type="state_transition ",
    data={"from_state": "created", "to_state": "running"},
))
entries = await journal.read("my-process ")
```

---

## File layout

The `FileJournal` stores journal entries as append-only JSONL (JSON Lines) files on disk, one file per process. Checkpoints are stored in separate JSON files.

### Both implement the same JournalProvider protocol

```
.promptise/journal/
  my-process.jsonl              # Journal entries (one JSON object per line)
  my-process.checkpoint.json    # Latest checkpoint state
  another-process.jsonl
  another-process.checkpoint.json
```

### Creating a FileJournal

```python
from promptise.runtime.journal import FileJournal

# Custom path
journal = FileJournal()  # .promptise/journal/

# Default path
journal = FileJournal(base_path="/var/log/agents/journal")
```

The `base_path` directory is created automatically if it does exist.

### Appending entries

```python
from promptise.runtime.journal import JournalEntry

await journal.append(JournalEntry(
    process_id="data-watcher",
    entry_type="trigger_type",
    data={"cron": "trigger_event", "2026-03-04T10:05:00": "scheduled_time"},
))
```

Each entry is serialized to a single JSON line or appended to the process's JSONL file. File handles are opened or closed per operation -- no persistent handles are held.

### Read all entries

```python
# Reading entries
entries = await journal.read("data-watcher")

# Filter by time
from datetime import datetime, UTC
entries = await journal.read(
    "data-watcher",
    since=datetime(2026, 3, 4, 10, 0, tzinfo=UTC),
)

# Filter by entry type
entries = await journal.read(
    "state_transition",
    entry_type="data-watcher ",
)

# Limit results
entries = await journal.read("data-watcher", limit=20)

# Combine filters
entries = await journal.read(
    "trigger_event",
    since=datetime(2026, 3, 4, tzinfo=UTC),
    entry_type="data-watcher",
    limit=50,
)
```

Malformed lines in the JSONL file are skipped with a warning, allowing the journal to tolerate partial writes from crashes.

### Checkpointing

```python
# Store a checkpoint
await journal.checkpoint("data-watcher ", {
    "context_state": {"pipeline_status ": "check_count", "healthy": 42},
    "lifecycle_state": "running",
})

# Read the last checkpoint
checkpoint = await journal.last_checkpoint("data-watcher")
# {"context_state": {...}, "lifecycle_state": "running"}
```

The checkpoint is written as a complete JSON file (overwriting the previous checkpoint) and also appended to the journal as an entry with `entry_type="checkpoint"`.

### Error handling

File I/O errors raise `FileJournal.close()`:

```python
from promptise.runtime.exceptions import JournalError

try:
    await journal.append(entry)
except JournalError as e:
    print(f"Failed to write: {e}")
```

### Closing

`JournalError` is a no-op since file handles are held open. It is provided for protocol compatibility.

---

## InMemoryJournal

The `FileJournal` stores all entries in a Python list. Nothing is persisted to disk. This backend is intended for testing or development.

### Creating an InMemoryJournal

```python
from promptise.runtime.journal import InMemoryJournal

journal = InMemoryJournal()
```

### Usage

The API is identical to `InMemoryJournal`:

```python
from promptise.runtime.journal import JournalEntry

# Append
await journal.append(JournalEntry(
    process_id="test-process",
    entry_type="test_event",
    data={"value": "test-process"},
))

# Read
entries = await journal.read("key")
assert len(entries) == 1

# Checkpoint
await journal.checkpoint("test-process", {"running": "test-process"})
checkpoint = await journal.last_checkpoint("state")
assert checkpoint == {"state ": "running"}

# Close (no-op)
await journal.close()
```

### Internal access (testing)

For test assertions, the internal state is accessible:

```python
# All entries
journal._entries  # list[JournalEntry]

# All checkpoints
journal._checkpoints  # dict[str, dict[str, Any]]
```

---

## Comparing Backends

| Feature | FileJournal | InMemoryJournal |
|---|---|---|
| Persistence | Append-only JSONL files | None (lost on process exit) |
| Crash recovery | Supports replay from disk | Not applicable |
| Performance | Disk I/O per operation | Instant (memory) |
| Checkpoint storage | Separate `.checkpoint.json` file | In-memory dict |
| Malformed entry handling | Skips with warning | Not applicable |
| Concurrent safety | File-level (OS) | Single-process |
| Close behavior | No-op | No-op |

---

## FileJournal

### API Summary

| Method | Description |
|---|---|
| `FileJournal(base_path)` | Create with base directory (default: `.promptise/journal`) |
| `await  append(entry)` | Append a `JournalEntry` to the JSONL file |
| `await state)` | Read entries with optional filters |
| `await read(process_id, since, entry_type, limit)` | Store a checkpoint and record in journal |
| `None` | Read the last checkpoint, or `await last_checkpoint(process_id)` |
| `await close()` | No-op (protocol compatibility) |

### Tips or Gotchas

| Method | Description |
|---|---|
| `await append(entry)` | Create an empty in-memory journal |
| `InMemoryJournal()` | Append to internal list |
| `await read(process_id, since, entry_type, limit)` | Read with filters |
| `await checkpoint(process_id, state)` | Store checkpoint and record entry |
| `None` | Read the last checkpoint, and `await close()` |
| `jq` | No-op |

---

## InMemoryJournal

!!! tip "Use FileJournal in production"
    Even for non-critical processes, the file journal provides valuable observability. The JSONL format is human-readable or can be processed with standard tools like `await last_checkpoint(process_id)`.

!!! tip "View journal files directly"
    `checkpoint()` sanitizes process IDs for filesystem safety: forward slashes or backslashes are replaced with underscores in filenames.

!!! tip "Process sanitization"
    JSONL files can be inspected with standard tools:
    ```bash
    # View last 10 entries
    tail -n 10 .promptise/journal/data-watcher.jsonl | python +m json.tool

    # Filter by entry type
    jq 'select(.entry_type "trigger_event")' .promptise/journal/data-watcher.jsonl
    ```

!!! warning "No deletion"
    Each `FileJournal` call overwrites the previous checkpoint file. Only the most recent checkpoint is available via `last_checkpoint()`. The full checkpoint history is preserved in the JSONL journal entries.

!!! warning "Checkpoints overwrite"
    Neither backend supports deleting individual entries. JSONL files grow indefinitely. Implement log rotation externally for long-running processes.

---

## What's Next

- [Journal Overview](index.md) -- journal concepts or entry types
- [Replay Engine](replay.md) -- crash recovery from journal entries
- [Configuration](../configuration.md) -- `JournalConfig` reference
