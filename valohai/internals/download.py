from __future__ import annotations

import contextlib
import os
import tempfile
from pathlib import Path
from typing import Any

from requests import Response

from valohai.internals.api_calls import send_api_request
from valohai.internals.utils import get_sha256_hash, uri_to_filename


def resolve_datum(datum_id: str) -> dict[str, Any]:
    datum_id_or_alias = datum_id
    try:
        from valohai_cli.api import request  # type: ignore
    except ImportError as ie:
        raise RuntimeError("Can't resolve datum without valohai-cli") from ie

    try:
        from uuid import UUID

        UUID(datum_id_or_alias, version=4)
        resp_by_id: Response = request(
            url=f"/api/v0/data/{datum_id_or_alias}", method="GET"
        )
        resp_by_id.raise_for_status()
        data = resp_by_id.json()
    except ValueError:
        from valohai_cli.settings import settings  # type: ignore

        project = settings.get_project(".")
        if project is None:
            raise RuntimeError(
                f"Can't resolve datum alias '{datum_id_or_alias}' without a project"
                ", linked by valohai-cli"
            )
        resp_by_alias: Response = request(
            url=f"/api/v0/datum-aliases/resolve/?name={datum_id_or_alias}&project={project.id}",
            method="GET",
        )
        resp_by_alias.raise_for_status()
        data = resp_by_alias.json()["datum"]

    assert isinstance(data, dict)
    return data


def verify_datum(
    datum_obj: dict[str, Any],
    input_folder_path: str | None = None,
    *,
    file_path: str | None = None,
) -> str:
    datum_file_path: str
    if input_folder_path is not None:
        filename = datum_obj["name"]
        datum_file_path = str(os.path.join(input_folder_path, filename))
    elif file_path is not None:
        datum_file_path = file_path
    else:
        raise ValueError(
            "either input folder path or file path (keyword-only argument) must be given"
        )
    if os.path.exists(datum_file_path) and datum_obj["sha256"] == get_sha256_hash(
        datum_file_path
    ):
        return datum_file_path
    raise Exception(
        f"The local file {datum_file_path!r} does not exist, "
        f"or its checksum does not match with datum {datum_obj['id']}."
    )


# TODO: This is close to valohai-local-run. Possibility to merge.
def download_url(url: str, path: str, force_download: bool = False) -> str:
    if not os.path.isfile(path) or force_download:
        if url.startswith("datum://"):
            input_folder_path = os.path.dirname(path)
            datum_id_or_alias = uri_to_filename(url)
            datum_obj = resolve_datum(datum_id_or_alias)
            filename = datum_obj["name"]
            file_path = os.path.join(input_folder_path, filename)

            # it's safe to import valohai_cli, because resolve_datum bails out if it is not available
            from valohai_cli.api import request

            download_response = request(
                url=f"/api/v0/data/{datum_obj['id']}/download/", method="GET"
            )
            download_response.raise_for_status()
            _do_download(download_response.json()["url"], file_path)

            path = verify_datum(datum_obj, file_path=file_path)
        else:
            _do_download(url, path)
    else:
        print(f"Using cached {path}")  # noqa

    return path


def _do_download(url: str, path: str) -> None:
    try:
        import requests
    except ImportError as ie:
        raise RuntimeError(
            f"The `requests` module must be available for download support (attempting to download {url})"
        ) from ie

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {url} -> {path}")  # noqa

    # Stage on the destination filesystem so a completed download can replace
    # the old file atomically, even when the system temporary directory is elsewhere.
    with tempfile.TemporaryDirectory(
        prefix=".valohai-download-", dir=destination.parent
    ) as staging_dir:
        staged_file = Path(staging_dir) / "content"
        with requests.get(url, stream=True) as response:
            response.raise_for_status()
            content_length = response.headers.get("content-length")
            total = int(content_length) if content_length is not None else None
            try:
                from tqdm import tqdm

                progress = tqdm(total=total, unit="iB", unit_scale=True)
            except ImportError:
                progress = contextlib.nullcontext()  # type: ignore

            with progress as bar, staged_file.open("wb") as output:
                for chunk in response.iter_content(1048576):
                    if bar:
                        bar.update(len(chunk))
                    output.write(chunk)

        staged_file.replace(destination)


def request_download_urls(input_id: str) -> dict[str, str]:
    """Request download URLs for the input from Valohai.

    Returns a dict of filename -> download URL for the given input.
    """
    try:
        import requests
    except ImportError as ie:
        raise RuntimeError("Can't download on demand without requests") from ie

    try:
        response = send_api_request(
            endpoint="input_request", params={"inputs": [input_id]}
        )
        response.raise_for_status()
    except requests.RequestException as e:
        raise RuntimeError("Could not get new input download URLs") from e

    # While we should only get the single input we request in the response, this does handle the case
    # that we also get unrelated inputs.
    return {
        input_file["filename"]: input_file["url"]
        for input_request in response.json()
        for input_file in input_request["files"]
        if input_file["input_id"] == input_id
    }
