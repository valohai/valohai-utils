from __future__ import annotations

import glob
import os
from collections.abc import Iterable
from typing import Any

from requests.exceptions import InvalidSchema
from valohai_yaml.utils import listify

from valohai.internals.download import download_url, request_download_urls
from valohai.internals.download_type import DownloadType
from valohai.internals.utils import uri_to_filename


class FileInfo:
    def __init__(
        self,
        *,
        name: str,
        uri: str | None = None,
        path: str | None = None,
        size: int | None = None,
        checksums: dict[str, str] | None = None,
        metadata: list[dict[str, Any]] | None = None,
        datum_id: str | None = None,
    ) -> None:
        self.name = str(name)
        self.uri = str(uri) if uri else None
        self.download_url = self.uri
        self.checksums = dict(checksums) if checksums else {}
        self.path = str(path) if path else None
        self.size = int(size) if size else None
        self.metadata = list(metadata) if metadata else []
        self.datum_id = str(datum_id) if datum_id else None

    def is_downloaded(self) -> bool | None:
        return bool(self.path and os.path.isfile(self.path))

    def download(self, path: str, force_download: bool = False) -> None:
        if not self.download_url:
            raise ValueError("Can not download file with no URI")
        self.path = download_url(
            self.download_url, os.path.join(path, self.name), force_download
        )
        # TODO: Store size & checksums if they become useful

    @classmethod
    def from_json_data(cls, json_data: dict[str, Any]) -> FileInfo:
        return cls(
            name=json_data["name"],
            uri=json_data.get("uri"),
            path=json_data.get("path"),
            size=json_data.get("size"),
            checksums=json_data.get("checksums"),
            metadata=json_data.get("metadata"),
            datum_id=json_data.get("datum_id"),
        )


class InputInfo:
    def __init__(self, files: Iterable[FileInfo], input_id: str | None = None):
        self.files = list(files)
        self.input_id = input_id

    def is_downloaded(self) -> bool:
        if not self.files:
            return False

        return all(f.is_downloaded() for f in self.files)

    def download_if_necessary(
        self, name: str, download: DownloadType = DownloadType.OPTIONAL
    ) -> None:
        if (
            download == DownloadType.ALWAYS
            or not self.is_downloaded()
            and download == DownloadType.OPTIONAL
        ):
            from valohai.paths import get_inputs_path

            path = get_inputs_path(name)
            os.makedirs(path, exist_ok=True)
            if self.input_id:
                # Resolve download URLs from Valohai before downloading
                filenames_to_urls = request_download_urls(self.input_id)
                for file in self.files:
                    if not file.is_downloaded():
                        file.download_url = filenames_to_urls[file.name]
            for f in self.files:
                try:
                    f.download(path, force_download=(download == DownloadType.ALWAYS))
                except InvalidSchema as exc:
                    if self.input_id or (f.download_url or "").lower().startswith(
                        ("http://", "https://", "datum://")
                    ):
                        raise
                    raise InvalidSchema(
                        f"Cannot download input {name!r} directly. Check that the input is "
                        "defined for this step in valohai.yaml. For local runs, use a "
                        "local file or an HTTP(S) URL."
                    ) from exc

    @classmethod
    def from_json_data(cls, json_data: dict[str, Any]) -> InputInfo:
        return cls(
            input_id=json_data.get("input_id"),
            files=[FileInfo.from_json_data(d) for d in json_data.get("files", ())],
        )

    @classmethod
    def from_urls_and_paths(cls, urls_and_paths: str | list[str]) -> InputInfo:
        files = []

        for value in listify(urls_and_paths):
            # TODO: this cast shouldn't be required,
            #       but listify()'s types are wonky with new mypy
            value = str(value)
            if "://" not in value:  # The string is a local path
                for path in glob.glob(value):
                    files.append(
                        FileInfo(
                            name=os.path.basename(path),
                            uri=None,
                            path=path,
                            size=None,
                            checksums=None,
                        )
                    )
            else:  # The string is an URL
                files.append(
                    FileInfo(
                        name=uri_to_filename(value),
                        uri=value,
                        path=None,
                        size=None,
                        checksums=None,
                    )
                )

        return cls(files=files)
