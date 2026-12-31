from __future__ import annotations

import os

from valohai.config import is_running_in_valohai
from valohai.internals import global_state, vfs
from valohai.internals.download_type import DownloadType
from valohai.internals.global_state_loader import load_global_state_if_necessary
from valohai.internals.input_info import InputInfo
from valohai.paths import get_inputs_path


def get_input_vfs(
    name: str,
    process_archives: bool = True,
    download_type: DownloadType = DownloadType.OPTIONAL,
) -> vfs.VFS:
    v = vfs.VFS()
    ii = get_input_info(name)
    if ii and ii.empty_default and not is_running_in_valohai():
        # A local input without a source may have been populated manually.
        root = get_inputs_path(name)
        if os.path.isdir(root):
            vfs.find_files(v, root, process_archives=process_archives)
    elif ii:
        ii.download_if_necessary(name, download_type)
        for file_info in ii.files:
            assert file_info.path
            vfs.add_disk_file(
                v,
                name=file_info.name,
                path=file_info.path,
                process_archives=process_archives,
            )

    return v


def get_input_info(name: str) -> InputInfo | None:
    load_global_state_if_necessary()
    return global_state.inputs.get(name, None)
