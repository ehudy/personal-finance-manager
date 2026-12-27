"""Everything that differs between operating systems.

No other package may check which system it runs on (decision A14). This package uses only
Python's standard library, because the launcher needs it before and during an update.
"""

from pfm.system.files import flush_file, new_private_file, private_folder, remove_folder, replace_file, write_private
from pfm.system.folders import default_data_folder, is_read_only, storage_places, storage_problem
from pfm.system.lock import FolderLock
from pfm.system.network import PortInUse, loopback_socket, trusted_certificates
from pfm.system.process import (
    background_process,
    command_line,
    end_process,
    one_interruption,
    own_group,
    wait_for_end,
)
from pfm.system.shortcut import create_shortcut
from pfm.system.tools import ask_in_terminal, describe_system, find_program, package_file, packaged_python, venv_python

__all__ = [
    "FolderLock",
    "PortInUse",
    "ask_in_terminal",
    "background_process",
    "command_line",
    "create_shortcut",
    "default_data_folder",
    "describe_system",
    "end_process",
    "find_program",
    "flush_file",
    "is_read_only",
    "loopback_socket",
    "new_private_file",
    "one_interruption",
    "own_group",
    "package_file",
    "packaged_python",
    "private_folder",
    "remove_folder",
    "replace_file",
    "storage_places",
    "storage_problem",
    "trusted_certificates",
    "venv_python",
    "wait_for_end",
    "write_private",
]
