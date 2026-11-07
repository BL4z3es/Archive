"""Transaction-level advisory lock ids shared across modules (one tenant database each)."""

# Held by every commit write (archive.commit.pipeline) and by embedder activation
# (archive.embed.registry), so an embedder swap never races a commit that is
# writing vectors to the old table (invariant I5).
COMMIT_LOCK = 0x434F4D4D  # "COMM"
