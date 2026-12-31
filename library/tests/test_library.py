import json
import os
import subprocess
import sys
import time
import warnings
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import research_bridge as rb
from research_bridge._git import read_git_info
from research_bridge._sender import _read_unsent_batch, pack_run, send_pending


def test_log_speed_and_local_persistence(tmp_path):
    sent_payloads = []

    def fake_transport(url, key, body):
        sent_payloads.append(json.loads(body))
        return True, 200, ""

    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        with rb.start(
            "LDM-13",
            config={"lr": 0.001},
            seed=42,
            url="http://127.0.0.1:9999",
            key="rb_testkey",
            base_dir=tmp_path,
            transport=fake_transport,
        ) as run:
            start = time.perf_counter()
            for step in range(20_000):
                run.log({"loss": 1.0 / (step + 1)}, step=step)
            elapsed = time.perf_counter() - start
            avg_microseconds = (elapsed / 20_000) * 1_000_000
            assert avg_microseconds < 50.0, f"log() took {avg_microseconds:.1f} us on average"

    events_file = tmp_path / "runs" / run.id / "events.jsonl"
    assert events_file.is_file()
    lines = events_file.read_text(encoding="utf-8").splitlines()
    # start + 20,000 metrics + finish
    assert len(lines) == 20_002
    assert len(sent_payloads) > 0


def test_stopped_server_and_replay(tmp_path):
    def down_transport(url, key, body):
        return False, None, "connection refused"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with rb.start(
            "LDM-1",
            url="http://127.0.0.1:9999",
            base_dir=tmp_path,
            transport=down_transport,
        ) as run:
            run.log({"loss": 0.5}, step=1)
    assert any("could not be reached" in str(w.message) for w in caught)

    received = []

    def up_transport(url, key, body):
        received.append(json.loads(body))
        return True, 200, ""

    sent = send_pending(base_dir=tmp_path, url="http://127.0.0.1:9999", transport=up_transport)
    assert sent == 1
    assert len(received) == 1
    records = received[0]["resourceLogs"][0]["scopeLogs"][0]["logRecords"]
    assert len(records) == 3  # start, metric, finish


def test_wrong_key_stops_sending_and_keeps_file(tmp_path):
    calls = 0

    def refused_transport(url, key, body):
        nonlocal calls
        calls += 1
        return False, 401, "Unauthorized"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with rb.start(
            "LDM-1",
            url="http://127.0.0.1:9999",
            key="rb_bad",
            base_dir=tmp_path,
            transport=refused_transport,
        ) as run:
            run.log({"loss": 0.1}, step=1)
            run.log({"loss": 0.2}, step=2)

    assert calls == 1
    assert any("refused the script key" in str(w.message) for w in caught)
    assert (tmp_path / "runs" / run.id / "events.jsonl").is_file()


def test_exception_marks_run_failed_and_reraises(tmp_path):
    run = rb.start("LDM-1", base_dir=tmp_path)

    def boom():
        with run:
            run.log({"loss": 1.0}, step=0)
            raise RuntimeError("boom")

    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        with pytest.raises(RuntimeError, match="boom"):
            boom()

    lines = (tmp_path / "runs" / run.id / "events.jsonl").read_text(encoding="utf-8").splitlines()
    last = json.loads(lines[-1])
    assert last["kind"] == "fail"
    assert last["error"] == "RuntimeError"


def test_predictions_only_right_or_wrong_and_pack_rbrun(tmp_path):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with rb.start("LDM-1", base_dir=tmp_path) as run:
            run.predictions(
                ["d1", "d2"],
                ["cat", "dog"],
                ["cat", "bird"],
                only_right_or_wrong=True,
            )
    assert any("only document IDs and right/wrong" in str(w.message) for w in caught)
    lines = [
        json.loads(line)
        for line in (tmp_path / "runs" / run.id / "events.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    pred_event = next(e for e in lines if e["kind"] == "predictions")
    assert pred_event["rows"] == [
        {"document_id": "d1", "right": True},
        {"document_id": "d2", "right": False},
    ]

    packed = pack_run(run.id, output=tmp_path / "out.rbrun", base_dir=tmp_path)
    assert packed.is_file()
    with zipfile.ZipFile(packed, "r") as zf:
        assert "events.jsonl" in zf.namelist()


def test_non_zero_distributed_rank_records_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("RANK", "1")
    with rb.start("LDM-1", base_dir=tmp_path) as run:
        run.log({"loss": 0.5}, step=1)
    assert not (tmp_path / "runs" / run.id).exists()


def test_full_disk_warns_once_and_never_raises(tmp_path, monkeypatch):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with rb.start("LDM-1", base_dir=tmp_path) as run:

            def fail_write(_data):
                raise OSError(28, "No space left on device")

            assert run._handle is not None
            monkeypatch.setattr(run._handle, "write", fail_write)
            run.log({"loss": 0.1}, step=1)
            run.log({"loss": 0.2}, step=2)

    disk_warnings = [w for w in caught if "could not write" in str(w.message)]
    assert len(disk_warnings) == 1


def test_qa_library_handles_path_decimal_nan_and_partial_lines(tmp_path):
    from decimal import Decimal

    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        with rb.start(
            "LDM-1",
            config={"out": tmp_path / "out"},
            base_dir=tmp_path,
        ) as run:
            run.log({"dec": Decimal("1.5"), "bad": float("nan")}, step=1)
            run.result("score", Decimal("2.25"))

    lines = [
        json.loads(line)
        for line in (tmp_path / "runs" / run.id / "events.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    metrics = [e for e in lines if e["kind"] == "metric"]
    assert len(metrics) == 1
    assert metrics[0]["name"] == "dec"
    assert metrics[0]["value"] == 1.5
    results = [e for e in lines if e["kind"] == "result"]
    assert results[0]["value"] == 2.25

    # Half-written line is never skipped by _read_unsent_batch.
    from research_bridge._sender import _read_unsent_batch

    partial = tmp_path / "partial.jsonl"
    partial.write_text('{"n":1}\n{"n":2', encoding="utf-8")
    batch, next_line = _read_unsent_batch(partial, 0)
    assert batch == [{"n": 1}]
    assert next_line == 1


def test_predictions_from_generators_do_not_stop_the_script(tmp_path):
    with warnings.catch_warnings(record=True), rb.start("LDM-13", base_dir=tmp_path) as run:
        run.predictions((i for i in range(2)), iter("ab"), iter("aa"))

    lines = (tmp_path / "runs" / run.id / "events.jsonl").read_text(encoding="utf-8").splitlines()
    rows = next(json.loads(line) for line in lines if '"predictions"' in line)["rows"]
    assert [row["right"] for row in rows] == [True, False]


def test_a_damaged_line_does_not_hold_back_the_lines_after_it(tmp_path):
    events = tmp_path / "events.jsonl"
    events.write_text('{"number":1}\n{"numb{"number":2}\n{"number":3}\n{"numb', encoding="utf-8")

    batch, next_line = _read_unsent_batch(events, 0)

    assert [event["number"] for event in batch] == [1, 3]
    assert next_line == 3


def _commit_one_file(folder):
    git = ["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t"]
    (folder / "file").write_text("content\n", encoding="utf-8")
    (folder / "link").symlink_to("file")
    for arguments in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "start"]):
        subprocess.run([*git, *arguments], check=True)  # noqa: S603 (fixed git commands)


def test_a_clean_folder_with_links_and_touched_files_is_clean(tmp_path):
    _commit_one_file(tmp_path)
    os.utime(tmp_path / "file", (1, 1))

    assert read_git_info(tmp_path)[1:] == (False, [])


def test_a_changed_file_of_the_same_size_is_found(tmp_path):
    _commit_one_file(tmp_path)
    (tmp_path / "file").write_text("CONTENT\n", encoding="utf-8")
    os.utime(tmp_path / "file", (1, 1))

    assert read_git_info(tmp_path)[1:] == (True, ["file"])
