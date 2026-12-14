"""Archive memory provider for Hermes Agent: copy this folder to $HERMES_HOME/plugins/archive/.

Needs Archive installed in Hermes' Python environment: pip install "archive-memory[embed]".
"""

from archive.integrations.hermes import ArchiveMemoryProvider, register

__all__ = ["ArchiveMemoryProvider", "register"]
