"""Preparation, finalizer, session list, import and breathing sound of the session
app (software/session_app/prep.py, after.py, sessions.py, breathing.py). SYNTHETIC
recordings: verifies code only."""

import csv
import json
import wave
from pathlib import Path

import pytest

from software.session_app import after, breathing, prep, sessions
from software.device.synthetic_session import SessionSpec
from tests.device_fixtures import cuff_row, make_recording, write_cuff_log

ROOT = Path(__file__).resolve().parents[1]
CONFIG_V1 = json.loads((ROOT / "configs/session_app/session_app_v1.json").read_text(
    encoding="utf-8"))
TEMPLATE = json.loads((ROOT / "configs/session_app/session_metadata_template_v1.json")
                      .read_text(encoding="utf-8"))
DEVICE_CONFIG = ROOT / "configs/data/device_session_v2.json"
BUILD = {"env": "esp32s3_devkitc_all_real_fifo", "app_version": "e35208a",
         "elf_sha256": "3aca4078fc0516c86d990a443e01037a5c60c47e02932c1c7f28c82afdad791a",
         "idf_version": "5.5.3", "commit": "e35208a37fcb6e63e07133783be4bec1e0cd9deb"}


# -- preparation ---------------------------------------------------------------------
def test_participant_mode_stays_closed_until_every_value_is_filled(tmp_path):
    missing = prep.participant_missing(CONFIG_V1, ROOT)
    # The shipped config has the study ADC range (16 384 nA, decided 2026-12-03)
    # and the research build (sync validation passed 2026-12-08); the other four
    # values are still empty.
    assert len(missing) == 4
    assert not any("spo2_adc_rge" in m for m in missing)
    assert not any("research_firmware" in m for m in missing)
    cfg = json.loads(json.dumps(CONFIG_V1))
    fw = tmp_path / "fw.json"
    fw.write_text(json.dumps({"builds": [BUILD]}), encoding="utf-8")
    cfg["participant"].update(approved_protocol_version="v0.3", staff=["NV1", "NV2"],
                              cuff_device_model="Model X", spo2_adc_rge=0,
                              boards=["B01"], research_firmware=str(fw))
    assert prep.participant_missing(cfg, ROOT) == []   # 0 is a valid ADC range
    cfg["participant"]["staff"] = ["NV1", "NV1"]
    assert prep.participant_missing(cfg, ROOT) == ["ít nhất hai mã người trực (staff)"]
    with pytest.raises(prep.PrepError, match="khác nhau"):
        prep.staff_ok({"participant": {"staff": ["NV1", "NV2"]}}, "NV1", "NV1")


def test_visits_are_allocated_once_and_session_2_needs_session_1(tmp_path):
    raw = tmp_path / "raw"
    assert prep.next_subject(raw) == "SUB001"
    with pytest.raises(prep.PrepError, match="chưa có buổi 1"):
        prep.allocate(raw, "SUB001", "S002", {})
    folder = prep.allocate(raw, "SUB001", "S001", {"config_version": "session-app-v1"})
    assert json.loads((folder / "visit.json").read_text("utf-8"))["subject_id"] == "SUB001"
    with pytest.raises(prep.PrepError, match="khôi phục"):
        prep.allocate(raw, "SUB001", "S001", {})
    assert prep.next_subject(raw) == "SUB002"
    with pytest.raises(prep.PrepError, match="S001 hoặc S002"):
        prep.visit_dir(raw, "SUB001", "S003")
    assert prep.gap_days(raw, "SUB001") < 1
    (folder / "cal1").mkdir()
    assert prep.next_recording(folder, "cal") == "cal2"
    assert prep.next_recording(folder, "meas") == "meas1"


def test_metadata_from_the_template_is_valid_and_carries_the_lock(tmp_path):
    lock = {"green": 0x20, "red": 0x24, "ir": 0x1C, "outside_dc_range": ["green"]}
    meta = prep.build_metadata(TEMPLATE, "SUB001", "S001", lock, BUILD, "B01")
    assert meta["ppg_led_lock"] == lock and meta["firmware_version"] == "e35208a"
    assert "ppg_led_lock" not in meta["null_reasons"]
    cal = prep.build_metadata(TEMPLATE, "SUB001", "S001", None, BUILD, "B01")
    assert "chỉnh LED" in cal["null_reasons"]["ppg_led_lock"]
    # Session 2 takes the lock of the first measurement recording of session 1.
    raw = tmp_path / "raw"
    s1 = prep.allocate(raw, "SUB001", "S001", {})
    for name, code in (("meas1", 0x20), ("meas2", 0x30)):
        (s1 / name).mkdir()
        m = prep.build_metadata(TEMPLATE, "SUB001", "S001", {**lock, "green": code},
                                BUILD, "B01")
        (s1 / name / "session_metadata.json").write_text(json.dumps(m), encoding="utf-8")
    found, path, digest = prep.session1_lock(raw, "SUB001")
    assert found["green"] == 0x20 and path.parent.name == "meas1" and len(digest) == 64


def test_device_check_and_checklist():
    regs = {"0x0A": "0x6B"}                      # ADC range 3 (16 384 nA)
    identity = {k: BUILD[k] for k in ("app_version", "elf_sha256", "idf_version")}
    assert prep.check_device(identity, regs, [BUILD], 3, True) == []
    problems = prep.check_device({**identity, "elf_sha256": "0" * 64}, regs, [BUILD], 1,
                                 False)
    assert len(problems) == 3
    items = prep.checklist(CONFIG_V1)
    answers = ["met"] * len(items)
    answers[1] = ("not_applicable", "tạm bỏ theo quyết định của nhóm")
    record = prep.checklist_record(CONFIG_V1, "abc", answers)
    assert record["items"][1]["answer"] == "not_applicable"
    answers[2] = ("not_applicable", " ")
    with pytest.raises(prep.PrepError, match="thiếu lý do"):
        prep.checklist_record(CONFIG_V1, "abc", answers)


# -- finalizer -------------------------------------------------------------------------
@pytest.fixture(scope="module")
def visit(tmp_path_factory):
    base = tmp_path_factory.mktemp("visit")
    folder = base / "raw" / "SUB009" / "S001"
    folder.mkdir(parents=True)
    spec = SessionSpec(duration_s=110, events=((1, 45.0), (1, 95.0)))
    make_recording(folder, spec, "meas1")
    make_recording(folder, SessionSpec(duration_s=20), "cal1")   # a zero-cuff run
    # A SYNTHETIC v0 recording has no study identity; the visit file says the same.
    (folder / "visit.json").write_text(json.dumps(
        {"subject_id": None, "session_id": None, "created_utc": "2026-11-29T00:00:00+00:00"}),
        encoding="utf-8")
    write_cuff_log(folder / "cuff_log.csv", [cuff_row("E01", "M0", 0, recording="meas1"),
                                             cuff_row("E02", "M0", 1, recording="meas1")],
                   v2=True)
    (folder / "session_journal.jsonl").write_text(
        json.dumps({"type": "preparation", "operator": "NV1", "monitor": "NV2"}) + "\n",
        encoding="utf-8")
    return base, folder


def test_reconcile_finds_wrong_and_reused_ordinals(visit):
    _, folder = visit
    rows = after.read_rows(folder / "cuff_log.csv")
    assert after.reconcile(folder, rows) == []
    bad = [dict(rows[0]), dict(rows[1], t0_event_ordinal="0"),
           dict(rows[0], event_id="E03", device_session_id="9"),
           dict(rows[0], event_id="E04", t0_event_ordinal="", recording="meas1")]
    problems = after.reconcile(folder, bad)
    assert any("already used" in p for p in problems)
    assert any("not in decode.json" in p for p in problems)
    assert any("no t0" in p for p in problems)


def test_finalize_ingests_every_run_indexes_reports_and_backs_up(visit, tmp_path):
    base, folder = visit
    interim = base / "interim"
    assert after.verify(folder) == {"cal1": None, "meas1": None}
    with pytest.raises(after.FinalizeError, match="not locked"):
        after.ingest(folder, interim, DEVICE_CONFIG)
    after.lock_cuff_log(folder)
    outs = after.ingest(folder, interim, DEVICE_CONFIG)
    assert sorted(o.name for o in outs) == ["cal1_s0", "meas1_s0"]   # zero-cuff run too
    index = after.index(folder, outs)
    assert index["event_ids"] == ["E01", "E02"] and index["runs_checked_against_recordings"]
    assert len(index["ingests"]) == 2
    report = after.report(folder, interim, outs)
    assert "E02" in (report / "form_A4.html").read_text(encoding="utf-8")
    assert "NV1" in (report / "form_A4.html").read_text(encoding="utf-8")
    state = after.status(folder, interim)
    assert state["cuff_log_locked"] and state["indexed"] and not state["closed"]
    dest = tmp_path / "usb"
    dest.mkdir()
    receipt = after.backup(folder, interim, dest)
    assert receipt["verified"] and any(k.startswith("interim/") for k in receipt["files"])
    assert after.status(folder, interim)["closed"]
    # The same visit imports on another machine only once, all or nothing.
    copy = Path(receipt["destination"])
    other_raw, other_interim = tmp_path / "other" / "raw", tmp_path / "other" / "interim"
    info = json.loads((copy / "raw" / "visit.json").read_text("utf-8"))
    info.update(subject_id="SUB009", session_id="S001")
    (copy / "raw" / "visit.json").write_text(json.dumps(info), encoding="utf-8")
    with pytest.raises(sessions.ImportErrorVisit, match="receipt"):
        sessions.import_visit(copy, other_raw, other_interim)
    assert not (other_raw / "SUB009").exists()


def finalized_visit(tmp_path):
    raw, interim = tmp_path / "raw", tmp_path / "interim"
    folder = prep.allocate(raw, "SUB001", "S001", {})
    (folder / "session_journal.jsonl").write_text('{"type": "visit_started"}\n',
                                                 encoding="utf-8")
    log = write_cuff_log(folder / "cuff_log.csv", [], v2=True)
    (folder / "session_index.json").write_text(json.dumps(
        {"cuff_log_sha256": after.sha256_file(log)}), encoding="utf-8")
    usb = tmp_path / "usb"
    usb.mkdir()
    return folder, interim, usb


def test_import_goes_through_once(tmp_path):
    folder, interim, usb = finalized_visit(tmp_path)
    copy = Path(after.backup(folder, interim, usb)["destination"])
    other_raw, other_interim = tmp_path / "o" / "raw", tmp_path / "o" / "interim"
    dest = sessions.import_visit(copy, other_raw, other_interim, "laptop-do")
    assert (dest / "import_receipt.json").is_file()
    assert not any(p.name.startswith(".import_") for p in other_raw.iterdir())
    with pytest.raises(sessions.ImportErrorVisit, match="already exists"):
        sessions.import_visit(copy, other_raw, other_interim)


def test_session_list_reads_small_files(tmp_path):
    raw = tmp_path / "raw"
    s1 = prep.allocate(raw, "SUB001", "S001", {})
    (s1 / "session_journal.jsonl").write_text("\n".join(json.dumps(e) for e in (
        {"type": "labelled", "status": "valid"}, {"type": "labelled", "status": "no_result"},
        {"type": "attempt_aborted", "inflated": True}, {"type": "visit_stopped"})) + "\n",
        encoding="utf-8")
    prep.allocate(raw, "SUB001", "S002", {})
    rows = sessions.list_visits(raw)
    assert [(r["subject_id"], r["session_id"]) for r in rows] == [("SUB001", "S001"),
                                                                  ("SUB001", "S002")]
    assert rows[0]["inflations"] == 3 and rows[0]["stopped"] and not rows[0]["backed_up"]
    assert rows[1]["gap_days"] is not None and rows[1]["gap_days"] < 1


# -- breathing -----------------------------------------------------------------------
def test_breathing_file_has_the_cycle_of_the_config(tmp_path):
    cfg = {**CONFIG_V1["breathing"], "duration_s": 30}
    path = tmp_path / "pace.wav"
    assert breathing.make_wav(path, cfg) == 30
    with wave.open(str(path)) as w:
        assert w.getframerate() == cfg["sample_rate_hz"]
        assert w.getnframes() == 30 * cfg["sample_rate_hz"]
    assert breathing.phase_at(1.0, cfg) == ("hít vào", 3.0)
    assert breathing.phase_at(5.0, cfg) == ("thở ra", 5.0)
    assert breathing.phase_at(30.0, cfg) is None
    with pytest.raises(FileExistsError):
        breathing.make_wav(path, cfg)


def test_cuff_log_written_by_the_visit_matches_csv_columns(tmp_path):
    from software.device.session_ingest import CUFF_COLUMNS_V2

    path = write_cuff_log(tmp_path / "c.csv", [cuff_row("E01", "M0", 0)], v2=True)
    with open(path, newline="", encoding="utf-8") as handle:
        assert tuple(next(csv.reader(handle))) == CUFF_COLUMNS_V2


def test_import_refuses_extra_files_and_rolls_back_a_failed_publish(tmp_path, monkeypatch):
    folder, interim, usb = finalized_visit(tmp_path)
    (interim / "SUB001" / "S001").mkdir(parents=True)
    (interim / "SUB001" / "S001" / "r.txt").write_text("x", encoding="utf-8")
    copy = Path(after.backup(folder, interim, usb)["destination"])
    other_raw, other_interim = tmp_path / "o" / "raw", tmp_path / "o" / "interim"
    (copy / "raw" / "extra.txt").write_text("not in the receipt", encoding="utf-8")
    with pytest.raises(sessions.ImportErrorVisit, match="extra"):
        sessions.import_visit(copy, other_raw, other_interim)
    (copy / "raw" / "extra.txt").unlink()
    real = Path.rename

    def fail_raw(self, target):
        if Path(target).parent.name == "SUB001" and Path(target).name == "S001" and \
                "raw" in Path(target).parts:
            raise OSError("disk full")
        return real(self, target)
    monkeypatch.setattr(Path, "rename", fail_raw)
    with pytest.raises(OSError):
        sessions.import_visit(copy, other_raw, other_interim)
    assert not (other_interim / "SUB001" / "S001").exists()   # interim rolled back
    monkeypatch.setattr(Path, "rename", real)
    assert sessions.import_visit(copy, other_raw, other_interim).is_dir()


def test_relock_and_closure_rules(visit, tmp_path):
    _, folder = visit
    # The fixture visit is locked by the finalize test only when it ran first; lock here.
    digest = after.lock_cuff_log(folder)
    assert after.lock_cuff_log(folder) == digest           # same content: idempotent
    log = folder / "cuff_log.csv"
    original = log.read_text(encoding="utf-8")
    log.write_text(original.replace(",120,", ",121,", 1), encoding="utf-8")
    with pytest.raises(after.FinalizeError, match="changed after it was locked"):
        after.lock_cuff_log(folder)
    with pytest.raises(after.FinalizeError, match="reason"):
        after.correct_cuff_log(folder, " ")
    new = after.correct_cuff_log(folder, "typo on the paper form, SBP 121")
    assert after.locked_sha(folder) == new != digest
    log.write_text(original, encoding="utf-8")
    after.correct_cuff_log(folder, "back to the original")


def test_a_broken_recording_stops_the_finalizer_but_an_interrupted_one_does_not(tmp_path):
    folder = tmp_path / "raw" / "SUB001" / "S001"
    (folder / "meas1").mkdir(parents=True)
    (folder / "meas1" / "raw.bin").write_bytes(b"x")       # interrupted: no manifest
    assert after.verify(folder) == {"meas1": after.INTERRUPTED}
    (folder / "meas2").mkdir()
    (folder / "meas2" / "session_manifest.json").write_text("{}", encoding="utf-8")
    checked = after.verify(folder)
    assert checked["meas2"] not in (None, after.INTERRUPTED)
