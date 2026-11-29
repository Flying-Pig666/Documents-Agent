from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_VERIFY = ROOT / "data" / "fixture" / "verify.ps1"
EXPECTED_VERIFY = ROOT / "data" / "fixture" / "expected" / "verify-expected.ps1"
EXPECTED_BUILD = ROOT / "data" / "fixture" / "expected" / "build-expected.ps1"
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")

pytestmark = pytest.mark.skipif(
    POWERSHELL is None,
    reason="PowerShell is required for fixture script integration tests",
)


def _run_powershell(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    executable = POWERSHELL
    assert executable is not None
    return subprocess.run(
        [
            executable,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            *args,
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def test_fixture_verify_uses_script_directory_by_default() -> None:
    result = _run_powershell(FIXTURE_VERIFY)

    assert result.returncode == 0, result.stdout + result.stderr


def test_expected_verify_uses_script_directory_by_default() -> None:
    result = _run_powershell(EXPECTED_VERIFY)

    assert result.returncode == 0, result.stdout + result.stderr


def test_expected_build_is_deterministic_and_uses_lf(tmp_path: Path) -> None:
    fixture_copy = tmp_path / "fixture"
    shutil.copytree(ROOT / "data" / "fixture", fixture_copy)
    expected_copy = fixture_copy / "expected"
    build_script = expected_copy / "build-expected.ps1"

    first = _run_powershell(build_script, "-Root", str(fixture_copy))
    assert first.returncode == 0, first.stdout + first.stderr
    first_output = {
        path.name: path.read_bytes()
        for path in expected_copy.glob("*")
        if path.is_file() and path.name != "build-expected.ps1"
    }

    time.sleep(1.1)
    second = _run_powershell(build_script, "-Root", str(fixture_copy))
    assert second.returncode == 0, second.stdout + second.stderr
    second_output = {
        path.name: path.read_bytes()
        for path in expected_copy.glob("*")
        if path.is_file() and path.name != "build-expected.ps1"
    }

    assert second_output == first_output
    assert all(b"\r\n" not in content for content in second_output.values())


def test_expected_verify_checks_every_normal_snapshot(tmp_path: Path) -> None:
    fixture_copy = tmp_path / "fixture"
    shutil.copytree(ROOT / "data" / "fixture", fixture_copy)
    verify_script = fixture_copy / "expected" / "verify-expected.ps1"
    snapshot_path = (
        fixture_copy / "expected" / "txt-minimal-v02.expected.json"
    )
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    snapshot["fileSha256"] = "0" * 64
    snapshot_path.write_text(
        json.dumps(snapshot, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )

    result = _run_powershell(verify_script, "-Root", str(fixture_copy))

    assert result.returncode == 1
    assert "txt-minimal-v02.txt" in result.stdout


def test_fixture_verify_rejects_manifest_path_escape(tmp_path: Path) -> None:
    fixture_copy = tmp_path / "fixture"
    shutil.copytree(ROOT / "data" / "fixture", fixture_copy)
    content = b"fixture outside root\n"
    outside_path = tmp_path / "outside.txt"
    outside_path.write_bytes(content)

    manifest_path = fixture_copy / "hash-manifest.csv"
    with manifest_path.open(encoding="utf-8", newline="") as manifest:
        reader = csv.DictReader(manifest)
        fieldnames = reader.fieldnames
        rows = list(reader)
    assert fieldnames is not None
    rows[0]["file_path"] = "../outside.txt"
    rows[0]["file_name"] = "outside.txt"
    rows[0]["sha256_hash"] = hashlib.sha256(content).hexdigest()
    rows[0]["file_size"] = str(len(content))
    with manifest_path.open("w", encoding="utf-8", newline="") as manifest:
        writer = csv.DictWriter(
            manifest,
            fieldnames=fieldnames,
            lineterminator="\n",
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)

    result = _run_powershell(
        fixture_copy / "verify.ps1",
        "-Root",
        str(fixture_copy),
    )

    assert result.returncode == 1
    assert "outside fixture root" in result.stdout


def test_fixture_verify_rejects_missing_required_column(tmp_path: Path) -> None:
    fixture_copy = tmp_path / "fixture"
    shutil.copytree(ROOT / "data" / "fixture", fixture_copy)
    manifest_path = fixture_copy / "hash-manifest.csv"

    with manifest_path.open(encoding="utf-8", newline="") as manifest:
        reader = csv.DictReader(manifest)
        fieldnames = [name for name in reader.fieldnames or [] if name != "fixture_type"]
        rows = list(reader)
    with manifest_path.open("w", encoding="utf-8", newline="") as manifest:
        writer = csv.DictWriter(
            manifest,
            fieldnames=fieldnames,
            lineterminator="\n",
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)

    result = _run_powershell(
        fixture_copy / "verify.ps1",
        "-Root",
        str(fixture_copy),
    )

    assert result.returncode == 2
    assert "fixture_type" in result.stdout
