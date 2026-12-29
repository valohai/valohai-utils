import io
import os
import tarfile
import zipfile

import pytest

from valohai.internals.vfs import VFS, FileOnDisk, find_files


def _add_binary_to_tar(tf: tarfile.TarFile, name: str, content: bytes):
    tarinfo = tarfile.TarInfo(name)
    tarinfo.size = len(content)
    tf.addfile(tarinfo, io.BytesIO(content))


expected_contents = {
    "0quux.txt": b"Maista uudet maut",
    "dir1/1hello.txt": b"Hernekeitto",
    "dir1/2world.txt": b"Viina",
    "dir2/3spam.txt": b"Teline",
    "dir2/4eggs.txt": b"Johannes",
}


def make_vfs_files(tmpdir):
    zip_path = tmpdir.join("dir1").mkdir().join("example.zip")
    tar_path = tmpdir.join("dir2").mkdir().join("esimerkki.tar")
    raw_path = tmpdir.join("0quux.txt")

    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("1hello.txt", b"Hernekeitto")
        zf.writestr("2world.txt", b"Viina")

    with tarfile.TarFile.open(tar_path, "w") as tf:
        _add_binary_to_tar(tf, "3spam.txt", b"Teline")
        _add_binary_to_tar(tf, "4eggs.txt", b"Johannes")

    with open(raw_path, "w") as outf:
        outf.write("Maista uudet maut")


def test_vfs(tmpdir):
    make_vfs_files(tmpdir)
    names_that_should_be_cleaned = set()
    with VFS() as vfs:
        find_files(vfs, tmpdir, process_archives=True)
        direct_contents = {}
        open_read_contents = {}
        concrete_contents = {}
        for file in vfs.files:
            direct_contents[file.name] = file.read()

            with file.open() as of:
                open_read_contents[file.name] = of.read()

            with file.open() if not file.parent_file else file.open_concrete() as cf:
                # If os.open() can read the file, it's a concrete disk file
                fd = os.open(cf.name, os.R_OK)
                concrete_contents[file.name] = os.read(fd, 10_000)
                os.close(fd)
                if file.parent_file:
                    names_that_should_be_cleaned.add(cf.name)
        assert direct_contents == expected_contents
        assert concrete_contents == expected_contents
        assert open_read_contents == expected_contents

    assert not any(os.path.isfile(name) for name in names_that_should_be_cleaned)


@pytest.mark.parametrize("archive_type", ["zip", "tar"])
def test_open_concrete_path_traversal(tmp_path, monkeypatch, archive_type):
    temp_dir = tmp_path / "temp"
    temp_dir.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(temp_dir))
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    target = tmp_path / "pwned.txt"
    archive_path = input_dir / f"evil.{archive_type}"
    root_name = os.path.basename(FileOnDisk("", str(archive_path)).container_temp_root)

    valid_entries = {
        "sub/normal.txt": b"ok",
        f"../outside_dir/../{root_name}/ok.txt": b"sneaky-ok",
    }
    evil_entries = {
        "../../pwned.txt": b"pwned",
        str(target): b"pwned",
        ".": b"pwned",
        "sub/..": b"pwned",
    }
    all_entries = {**valid_entries, **evil_entries}

    if archive_type == "zip":
        with zipfile.ZipFile(archive_path, "w") as zf:
            for name, content in all_entries.items():
                zf.writestr(name, content)
    else:
        with tarfile.TarFile.open(archive_path, "w") as tf:
            for name, content in all_entries.items():
                _add_binary_to_tar(tf, name, content)

    with VFS() as vfs:
        find_files(vfs, str(input_dir), process_archives=True)
        for file, expected in zip(vfs.files, valid_entries.values()):
            with file.open_concrete() as f, open(f.name, "rb") as concrete:
                assert concrete.read() == expected
        for evil in vfs.files[len(valid_entries) :]:
            with pytest.raises(ValueError, match="Refusing to extract"):
                evil.open_concrete()

    assert not target.exists()
    assert not (temp_dir / "outside_dir").exists()
