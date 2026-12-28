"""Preparation, finalizer, session list, import and breathing sound of the session
app (software/session_app/prep.py, after.py, sessions.py, breathing.py). SYNTHETIC
recordings: verifies code only."""

import csv
import json
import wave
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts import device_session
from software.session_app import after, breathing, prep, sessions
from software.session_app.visit import Visit
from software.device.session_index import (
    check_visit_folder, correction_counts, read_journal,
)
from software.device.synthetic_session import SessionSpec
from tests.device_fixtures import (
    cuff_row, latency_files, make_recording, write_cuff_log,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "configs/session_app/session_app_v2.json").read_text(
    encoding="utf-8"))
TEMPLATE = json.loads((ROOT / "configs/session_app/session_metadata_template_v1.json")
                      .read_text(encoding="utf-8"))
DEVICE_CONFIG = ROOT / "configs/data/device_session_v2.json"
BUILD = {"env": "esp32s3_devkitc_all_real_fifo", "app_version": "e35208a",
         "elf_sha256": "3aca4078fc0516c86d990a443e01037a5c60c47e02932c1c7f28c82afdad791a",
         "idf_version": "5.5.3", "commit": "e35208a37fcb6e63e07133783be4bec1e0cd9deb"}


# -- preparation ---------------------------------------------------------------------
def test_participant_mode_stays_closed_until_every_value_is_filled(tmp_path, monkeypatch):
    missing = prep.participant_missing(CONFIG, ROOT)
    # The shipped config has the study ADC range (16 384 nA, decided 2026-12-03)
    # and the research build (sync validation passed 2026-12-08); the other four
    # values and the two latencies L are still empty.
    assert len(missing) == 6
    assert [m for m in missing if "độ trễ L" in m] == [
        "độ trễ L của ECG (mẫu metadata, 0xE1)",
        "độ trễ L của PPG xanh (mẫu metadata, 0xF1)"]
    assert not any("spo2_adc_rge" in m for m in missing)
    assert not any("research_firmware" in m for m in missing)
    old = json.loads((ROOT / "configs/session_app/session_app_v1.json").read_text("utf-8"))
    assert prep.participant_missing(old, ROOT) == ["config ứng dụng bản session-app-v2"]
    cfg = json.loads(json.dumps(CONFIG))
    fw = tmp_path / "fw.json"
    fw.write_text(json.dumps({"builds": [BUILD]}), encoding="utf-8")
    cfg["participant"].update(approved_protocol_version="v0.3", staff=["NV1", "NV2"],
                              cuff_device_model="Model X", spo2_adc_rge=0,
                              boards=["B01"], research_firmware=str(fw))
    assert len(prep.participant_missing(cfg, ROOT)) == 3   # both L and the board
    template, ingest = latency_files(tmp_path)
    monkeypatch.setattr(prep, "TEMPLATE", template)
    monkeypatch.setattr(prep, "INGEST_CONFIG", ingest)
    assert prep.participant_missing(cfg, ROOT) == []   # 0 is a valid ADC range
    cfg["participant"]["boards"] = ["B01", "B02"]
    assert prep.participant_missing(cfg, ROOT) == [
        "mã bo đã đo độ trễ (latency_setup.boards chưa có B02)"]
    cfg["participant"]["boards"] = ["B01"]
    setup = json.loads(ingest.read_text("utf-8"))
    setup["latency_setup"]["latency_l_us"]["0xF1"] += 1
    ingest.write_text(json.dumps(setup), encoding="utf-8")
    assert prep.participant_missing(cfg, ROOT) == [
        "độ trễ L của PPG xanh giống nhau ở mẫu metadata và latency_setup"]
    latency_files(tmp_path)
    cfg["participant"]["staff"] = ["NV1", "NV1"]
    assert prep.participant_missing(cfg, ROOT) == ["ít nhất hai mã người trực (staff)"]
    with pytest.raises(prep.PrepError, match="khác nhau"):
        prep.staff_ok({"participant": {"staff": ["NV1", "NV2"]}}, "NV1", "NV1")


def test_shipped_latency_is_the_same_in_both_files_and_names_its_source():
    # L is filled in twice (K5-06): in the metadata every recording copies and in the
    # setup the ingest compares it with, together with the board it was measured on.
    setup = json.loads(DEVICE_CONFIG.read_text("utf-8"))["latency_setup"]
    channels = TEMPLATE["channels"]
    assert {k: channels[k]["latency_l_us"] for k in setup["latency_l_us"]} == \
        setup["latency_l_us"]
    for key, value in setup["latency_l_us"].items():
        assert (value is None) == (channels[key]["latency_source"] is None)
    if any(v is not None for v in setup["latency_l_us"].values()):
        assert setup["boards"] and setup["status"] != "SETUP_DECIDED_VALUES_MISSING"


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
    assert prep.gap_days(raw, "SUB001") == 0
    start = datetime.fromisoformat(json.loads((folder / "visit.json").read_text("utf-8"))[
        "created_utc"])
    assert prep.gap_days(raw, "SUB001", now=start + timedelta(days=7)) == 7
    (folder / "cal1").mkdir()
    assert prep.next_recording(folder, "cal") == "cal2"
    assert prep.next_recording(folder, "meas") == "meas1"


def test_the_gap_counts_calendar_days_at_the_site_like_the_analysis():
    """23:30 to 00:30 at the site is one day, whatever the UTC date says."""
    from software.evaluation.rq1_analysis import session_windows, site_timezone

    rq1 = json.loads((ROOT / "configs/analysis/rq1_analysis_v2.json").read_text("utf-8"))
    assert prep.GAP_DAYS == tuple(rq1["session2_window_days"])
    now = datetime(2027, 3, 1, tzinfo=timezone.utc)
    assert prep.SITE.utcoffset(now) == site_timezone(rq1["site_utc_offset"]).utcoffset(now)
    first = datetime(2027, 2, 20, 16, 30, tzinfo=timezone.utc)          # 23:30 at the site
    for second, days in ((datetime(2027, 2, 20, 17, 30, tzinfo=timezone.utc), 1),
                         (datetime(2027, 2, 27, 16, 59, tzinfo=timezone.utc), 7),
                         (datetime(2027, 3, 20, 17, 0, tzinfo=timezone.utc), 29)):
        assert prep.calendar_days(first, second) == days
        cuffs = [{"subject": "SUB001", "session": n, "start": t}
                 for n, t in ((1, first), (2, second))]
        assert session_windows(cuffs, rq1)["SUB001"]["days"] == days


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
    config = json.loads(json.dumps(CONFIG))
    items = prep.checklist(config)
    answers = ["met"] * len(items)
    answers[1] = ("not_applicable", "tạm bỏ theo quyết định của nhóm")
    # The item on the ethics approval needs its number and a date that has come.
    assert "chấp thuận đạo đức" in items[config["checklist"]["approval_item"]]
    today = date(2027, 2, 15)
    for number, day, why in (("", "", "chưa có số"), ("12/QD", "", "chưa có số"),
                             ("12/QD", "15/02/2027", "YYYY-MM-DD"),
                             ("12/QD", "2027-02-16", "tương lai")):
        config["participant"]["ethics_approval"] = {"number": number, "date": day}
        with pytest.raises(prep.PrepError, match=why):
            prep.checklist_record(config, "abc", answers, today)
    other = [("not_applicable", "kiểm thiết bị trên thành viên nhóm"), *answers[1:]]
    assert prep.checklist_record(config, "abc", other, today)["items"][0][
        "answer"] == "not_applicable"
    config["participant"]["ethics_approval"] = {"number": "12/QD", "date": "2027-02-15"}
    record = prep.checklist_record(config, "abc", answers, today)
    assert record["items"][1]["answer"] == "not_applicable"
    assert record["ethics_approval"]["number"] == "12/QD"
    answers[2] = ("not_applicable", " ")
    with pytest.raises(prep.PrepError, match="thiếu lý do"):
        prep.checklist_record(config, "abc", answers, today)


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
    after.lock_cuff_log(folder)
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
    s1 = prep.allocate(raw, "SUB001", "S001", {"pilot": True})
    (s1 / "session_journal.jsonl").write_text("\n".join(json.dumps(e) for e in (
        {"type": "labelled", "status": "valid"}, {"type": "labelled", "status": "no_result"},
        {"type": "attempt_aborted", "inflated": True}, {"type": "visit_stopped"})) + "\n",
        encoding="utf-8")
    prep.allocate(raw, "SUB001", "S002", {})
    rows = sessions.list_visits(raw)
    assert [(r["subject_id"], r["session_id"]) for r in rows] == [("SUB001", "S001"),
                                                                  ("SUB001", "S002")]
    assert rows[0]["inflations"] == 3 and rows[0]["stopped"] and not rows[0]["backed_up"]
    assert rows[0]["pilot"] is True and rows[1]["gap_days"] == 0
    # Whole calendar days at the site: 23:30 on day 0 to 08:00 on day 7 is 7 days.
    for session, when in (("S001", "2027-02-20T16:30:00+00:00"),
                          ("S002", "2027-02-27T01:00:00+00:00")):
        path = raw / "SUB001" / session / "visit.json"
        path.write_text(json.dumps({**json.loads(path.read_text("utf-8")),
                                    "created_utc": when}), encoding="utf-8")
    assert sessions.list_visits(raw)[1]["gap_days"] == 7


# -- breathing -----------------------------------------------------------------------
def test_breathing_file_has_the_cycle_of_the_config(tmp_path):
    cfg = {**CONFIG["breathing"], "duration_s": 30}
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


PERSON = {"age_years": 23, "sex": "female", "handedness": "right",
          "arm_circumference_cm": 27.0, "cuff_size": "M"}


def short_visit(tmp_path, repeat=False):
    """A visit of two short recordings with one cuff each, its journal written by the
    visit rules (ids null: a SYNTHETIC v0 recording has no study identity). ``repeat``:
    the second cuff repeats the first, before which a motion was seen."""
    folder = tmp_path / "raw" / "SUB009" / "S001"
    folder.mkdir(parents=True)
    for n in (1, 2):
        make_recording(folder, SessionSpec(duration_s=66, seed=n, events=((1, 62.0),)),
                       f"meas{n}")
    (folder / "visit.json").write_text(json.dumps(
        {"subject_id": None, "session_id": None, "pilot": False, "participant": PERSON,
         "created_utc": "2026-11-29T01:00:00+00:00"}), encoding="utf-8")
    v = Visit("SUB009", "S001", CONFIG, pilot=False)
    v.start(0.0)
    for n, sbp in enumerate((131, 119)):                       # right arm, left arm
        v.open("SCREEN", 170.0 * n)
        v.label("valid", 170.0 * n + 40, sbp=sbp, dbp=78)
    for n, t in ((1, 400.0), (2, 580.0)):                      # second cuff on plan
        v.recording_started(f"meas{n}", t)
        v.device_session(1, t)
        again = repeat and n == 2
        v.open("M0", t + 55, **({"repeat_of": "E01", "repeat_reason": "observed_motion"}
                                if again else {}))
        if repeat and n == 1:
            v.send_mark("motion", t + 56)
            v.device_event(4, 7, t + 57)
        v.device_event(1, 0, t + 62)
        v.result_shown(t + 100)
        v.label("valid", t + 110, sbp=110 if again else 120, dbp=80, pulse=66)
    write_journal(folder, v.journal)
    return tmp_path, folder, v


def write_journal(folder, entries):
    (folder / "session_journal.jsonl").write_text("".join(
        json.dumps(e) + "\n" for e in entries), encoding="utf-8")


@pytest.fixture
def small(tmp_path):
    return short_visit(tmp_path)


def finish(base, folder, seconds=0):
    now = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    after.lock_cuff_log(folder)
    outs = after.ingest(folder, base / "interim", DEVICE_CONFIG, now)
    return outs, after.index(folder, outs)


def test_a_correction_is_traced_and_asks_for_a_new_ingest(small, tmp_path):
    base, folder, _ = small
    after.rebuild(folder, CONFIG)
    outs, first = finish(base, folder)
    assert first["revision"] == 1 and first["replaces"] is None
    assert first["pilot"] is False and first["participant"] == PERSON
    assert first["led_locks"] == after.led_locks(folder) != []
    assert first["slots_pressed"] == {"M0": 2, "M1": 0, "M2": 0}      # not the screening
    assert first["interarm"]["sbp_difference_mmhg"] == 12 and first["interarm"]["interarm_diff"]
    dest = tmp_path / "usb"
    dest.mkdir()
    after.backup(folder, base / "interim", dest, datetime(2027, 1, 1, tzinfo=timezone.utc))
    assert after.status(folder)["closed"]
    log = folder / "cuff_log.csv"
    before = log.read_bytes()
    # Two people: one corrects, another compares with the paper form.
    for reason, by, second in ((" ", "NV1", "NV2"), ("typo", "", "NV2"), ("typo", "NV1", ""),
                               ("typo", "NV1", None), ("typo", "NV1", "nv1 ")):
        with pytest.raises(after.FinalizeError, match="needed"):
            after.correct_cuff_log(folder, reason, by, second, [
                {"event_id": "E02", "column": "sbp_mmhg", "new": 124}], CONFIG)
    assert log.read_bytes() == before and after.corrections(folder) == []
    after.correct_cuff_log(folder, "gõ nhầm, phiếu ghi 124/82", "NV1", "NV2", [
        {"event_id": "E02", "column": "sbp_mmhg", "new": 124},
        {"event_id": "E02", "column": "dbp_mmhg", "new": 82},
        {"event_id": "E02", "column": "note", "new": ""},          # no change: not listed
        {"event_id": "*", "column": "participant.age_years", "new": "24"},
        {"event_id": "*", "column": "pilot", "new": "1"}], CONFIG)
    assert [(c["event_id"], c["column"], c["old"], c["new"], c["by"])
            for c in after.corrections(folder)] == [
        ("E02", "sbp_mmhg", "120", "124", "NV1"), ("E02", "dbp_mmhg", "80", "82", "NV1"),
        ("*", "participant.age_years", 23, 24, "NV1"), ("*", "pilot", "0", "1", "NV1")]
    # The visit had been ingested by then; no label moved to another attempt.
    assert {(c["checked_by"], c["index_revision"], c["after_ingest"])
            for c in after.corrections(folder)} == {("NV2", 1, True)}
    assert after.label_changes(folder) == []
    rows = after.read_rows(log)
    assert [(r["sbp_mmhg"], r["pilot"]) for r in rows] == [("120", "1"), ("124", "1")]
    state = after.status(folder)
    assert state["cuff_log_locked"] and not state["indexed"] and not state["closed"]
    with pytest.raises(ValueError, match="not the one the index"):
        check_visit_folder(folder / "session_index.json")
    # The earlier tables cannot be indexed again; a new ingest gives revision 2.
    with pytest.raises(ValueError, match="another cuff log"):
        after.index(folder, outs)
    _, second = finish(base, folder, seconds=5)
    assert second["revision"] == 2 and second["replaces"] == {
        "file": "session_index.json",
        "sha256": after.sha256_file(folder / "session_index.json")}
    assert second["pilot"] is True and second["participant"]["age_years"] == 24
    assert len(second["corrections"]) == 4
    assert check_visit_folder(folder / "session_index_2.json") == second
    state = after.status(folder)
    assert state["indexed"] and not state["closed"]       # the backup holds revision 1
    after.backup(folder, base / "interim", dest, datetime(2027, 1, 2, tzinfo=timezone.utc))
    assert after.status(folder)["closed"]
    # Every version of the log is in the journal.
    texts = [e["text"].encode() for e in read_journal(folder) if e["type"] == "outputs_written"]
    assert texts == [before]
    # A participant field is not in the cuff log: the index is out of date all the same.
    digest = after.correct_cuff_log(folder, "đo lại chu vi", "NV1", "NV2", [
        {"event_id": "*", "column": "participant.arm_circumference_cm", "new": "27,5"}], CONFIG)
    assert digest == after.sha256_file(log) == second["cuff_log_sha256"]
    state = after.status(folder)
    assert state["cuff_log_locked"] and not state["indexed"] and not state["closed"]
    with pytest.raises(ValueError, match="corrected after this index"):
        check_visit_folder(folder / "session_index_2.json")
    report = (after.report(folder, base / "interim", []) / "form_A4.html").read_text("utf-8")
    assert "27.5" in report and "<td>pilot</td>" in report


def test_a_visit_stopped_at_the_screening_is_indexed_too(tmp_path):
    """It took place, so its row of the planned-visit log says done and the analysis asks
    for its index (docs/data_convention.md section 4.7), although it has no recording."""
    folder = prep.allocate(tmp_path / "raw", "SUB001", "S001",
                           {"pilot": False, "participant": PERSON})
    v = Visit("SUB001", "S001", CONFIG, pilot=False)
    v.start(0.0)
    v.open("SCREEN", 1.0)
    v.label("valid", 41.0, sbp=118, dbp=76)
    v.stop_visit(60.0, "mệt")
    (folder / "session_journal.jsonl").write_text("".join(
        json.dumps(e) + "\n" for e in v.journal), encoding="utf-8")
    after.rebuild(folder, CONFIG)
    outs, index = finish(tmp_path, folder)
    assert outs == index["event_ids"] == index["ingests"] == index["led_locks"] == []
    assert (index["subject_id"], index["session_id"]) == ("SUB001", "S001")
    assert index["participant"] == PERSON and index["interarm"] is None
    assert index["slots_pressed"] == {"M0": 0, "M1": 0, "M2": 0}
    assert check_visit_folder(folder / "session_index.json") == index
    report = after.report(folder, tmp_path / "interim", outs)
    assert "SUB001 S001" in (report / "report.html").read_text(encoding="utf-8")
    usb = tmp_path / "usb"
    usb.mkdir()
    after.backup(folder, tmp_path / "interim", usb)
    assert after.status(folder)["closed"]


def test_session_2_sees_a_corrected_pilot_answer(tmp_path):
    raw = tmp_path / "raw"
    folder = prep.allocate(raw, "SUB001", "S001", {"pilot": False, "participant": PERSON})
    write_cuff_log(folder / "cuff_log.csv", [], v2=True)
    (folder / "session_journal.jsonl").write_text('{"type": "visit_started"}\n', "utf-8")
    assert prep.pilot_choice(raw, "SUB001", "S002", False) is False
    assert prep.session1_facts(raw, "SUB002") is None
    after.correct_cuff_log(folder, "bấm nhầm khi chuẩn bị", "NV1", "NV2", [
        {"event_id": "*", "column": "pilot", "new": "1"},
        {"event_id": "*", "column": "participant.cuff_size", "new": "L"}], CONFIG)
    assert [(c["old"], c["new"]) for c in after.corrections(folder)] == [("0", "1"),
                                                                         ("M", "L")]
    # The preparation screen of session 2 shows these, the check below asks for them.
    first = prep.session1_facts(raw, "SUB001")
    assert first["pilot"] is True and first["participant"]["cuff_size"] == "L"
    assert prep.pilot_choice(raw, "SUB001", "S002", True) is True
    with pytest.raises(prep.PrepError, match="ghi là pilot"):
        prep.pilot_choice(raw, "SUB001", "S002", False)


def test_changes_that_a_correction_refuses(small):
    base, folder, _ = small
    after.rebuild(folder, CONFIG)
    after.lock_cuff_log(folder)
    before = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    for change, message in (
            ({"event_id": "E01", "column": "phase", "new": "M1"}, "cannot be corrected"),
            ({"event_id": "E01", "column": "safety_stop", "new": "1"}, "cannot be corrected"),
            ({"event_id": "E09", "column": "sbp_mmhg", "new": "1"}, "cannot be corrected"),
            ({"event_id": "E01", "column": "pilot", "new": "1"}, "cannot be corrected"),
            ({"event_id": "*", "column": "pilot", "new": "yes"}, "0 or 1"),
            ({"event_id": "E01", "column": "dbp_mmhg", "new": "130"}, "DBP must be below"),
            ({"event_id": "E01", "column": "status", "new": "no_result"}, "only valid rows"),
            ({"event_id": "E01", "column": "t0_event_ordinal", "new": "7"}, "not an event"),
            ({"event_id": "*", "column": "participant.sex", "new": "x"}, "giới tính"),
            ({"event_id": "*", "column": "participant.arm_circumference_cm", "new": "270"},
             "chu vi"),
            ({"event_id": "*", "column": "participant.name", "new": "x"}, "no participant field")):
        with pytest.raises(ValueError, match=message):
            after.correct_cuff_log(folder, "x", "NV1", "NV2", [change], CONFIG)
        assert {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()} == before


def test_a_change_made_outside_the_app_is_seen_and_recorded(small):
    base, folder, _ = small
    after.rebuild(folder, CONFIG)
    log = folder / "cuff_log.csv"
    text = log.read_bytes()
    # Before the first lock too: a deleted row, then a changed value.
    log.write_bytes(b"\n".join(text.split(b"\n")[:-2]) + b"\n")
    for step in (lambda: after.lock_cuff_log(folder), lambda: after.correct_cuff_log(
            folder, "x", "NV1", "NV2", [{"event_id": "E01", "column": "note", "new": "n"}])):
        with pytest.raises(after.FinalizeError, match="changed outside the app"):
            step()
    with pytest.raises(after.FinalizeError, match="never added, removed"):
        after.correct_cuff_log(folder, "x", "NV1", "NV2")
    log.write_bytes(text.replace(b",120,", b",121,", 1))
    digest = after.correct_cuff_log(folder, "phiếu ghi 121", "NV2", "NV1")
    assert after.locked_sha(folder) == digest == after.sha256_file(log)
    assert [(c["event_id"], c["column"], c["old"], c["new"]) for c in
            after.corrections(folder)] == [("E01", "sbp_mmhg", "120", "121")]
    # A visit value edited on one row only is refused.
    good = log.read_bytes()
    first, second, third = good.decode().splitlines()
    cells = second.split(",")
    cells[list(csv.reader([first]))[0].index("pilot")] = "1"
    log.write_text("\n".join([first, ",".join(cells), third]) + "\n", encoding="utf-8")
    with pytest.raises(after.FinalizeError, match="same on every row"):
        after.correct_cuff_log(folder, "x", "NV1", "NV2")
    # A spreadsheet program rewrote the line ends, no value changed: restored.
    log.write_bytes(good.replace(b"\n", b"\r\n"))
    assert after.correct_cuff_log(folder, "saved by a spreadsheet", "NV1", "NV2") == digest
    assert log.read_bytes() == good and len(after.corrections(folder)) == 1


@pytest.mark.parametrize("left", [
    # What the end of its logger left of the two files: nothing, or what a power cut
    # leaves of a file that was being written.
    None, b"", b"\x00" * 4096, b'{"logger_version": "packet-lo'],
    ids=["none", "empty", "zeros", "half"])
def test_an_interrupted_recording_keeps_its_labels_without_its_signal(small, tmp_path, left):
    base, folder, _ = small
    after.rebuild(folder, CONFIG)
    for name in ("session_manifest.json", "decode.json"):      # its logger was killed
        if left is None:
            (folder / "meas1" / name).unlink()
        else:
            (folder / "meas1" / name).write_bytes(left)
    assert after.verify(folder) == {"meas1": after.INTERRUPTED, "meas2": None}
    with pytest.raises(after.FinalizeError, match="declare it interrupted"):
        after.lock_cuff_log(folder)
    with pytest.raises(after.FinalizeError, match="may still be closing"):
        after.declare_interrupted(folder, "meas1", "mất điện", "NV1")
    with pytest.raises(after.FinalizeError, match="not a recording without"):
        after.declare_interrupted(folder, "meas2", "mất điện", "NV1", idle_s=0)
    after.declare_interrupted(folder, "meas1", "mất điện", "NV1", idle_s=0)
    outs, index = finish(base, folder)
    assert [o.name for o in outs] == ["meas1_interrupted", "meas2_s0"]
    assert index["interrupted_recordings"] == ["meas1"] and index["event_ids"] == ["E01", "E02"]
    assert [(e["recording"], e["session_index"]) for e in index["ingests"]] == [
        ("meas1", None), ("meas2", 0)]
    (row,), (other,) = (after.read_rows(o / "cuff_features.csv") for o in outs)
    assert list(row) == list(other)                            # one table format
    assert (row["event_id"], row["sbp_mmhg"], row["phase"]) == ("E01", "120.0", "M0")
    assert row["flags"] == "ppg:led_not_locked;recording:interrupted"
    assert not any(row[c] for c in row if c.startswith(("ppg_r", "ppg_w", "ppg_a", "ppg_h",
                                                        "ecg_", "pat_")))
    # 400 s after the visit file, as the journal says.
    assert row["session_start_utc"] == "2026-11-29T01:06:40+00:00"
    assert after.status(folder)["indexed"]
    # A manifest that a power cut left unreadable is none; a real one makes the index
    # out of date.
    (folder / "meas1" / "session_manifest.json").write_bytes(b"\x00" * 300)
    assert after.verify(folder)["meas1"] == after.INTERRUPTED and after.status(folder)["indexed"]
    (folder / "meas1" / "session_manifest.json").write_text("{}", encoding="utf-8")
    assert not after.status(folder)["indexed"]
    (folder / "meas1" / "session_manifest.json").unlink()
    # The visit moves to another computer with its interrupted recording.
    info = {**json.loads((folder / "visit.json").read_text("utf-8")),
            "subject_id": "SUB009", "session_id": "S001"}
    (folder / "visit.json").write_text(json.dumps(info), encoding="utf-8")
    usb = tmp_path / "usb"
    usb.mkdir()
    copy = after.backup(folder, base / "interim", usb)["destination"]
    dest = sessions.import_visit(copy, tmp_path / "o" / "raw", tmp_path / "o" / "interim")
    assert after.status(dest)["recordings"] == {"meas1": after.INTERRUPTED, "meas2": None}


def test_a_readable_manifest_is_never_an_interrupted_recording(small):
    # A file changed after the logger finished is refused, not declared interrupted.
    base, folder, _ = small
    after.rebuild(folder, CONFIG)
    decode = folder / "meas1" / "decode.json"
    decode.write_bytes(decode.read_bytes()[:-20])
    with pytest.raises(after.FinalizeError, match="not a recording without a manifest"):
        after.declare_interrupted(folder, "meas1", "mất điện", "NV1", idle_s=0)
    with pytest.raises(after.FinalizeError, match="no readable decode.json"):
        after.lock_cuff_log(folder)
    assert "SHA-256 of decode.json differs" in after.verify(folder)["meas1"]
    with pytest.raises(ValueError, match="has a manifest"):
        device_session.run_interrupted(folder / "meas1", folder / "cuff_log.csv",
                                       DEVICE_CONFIG, base / "x", "2026-11-29T01:06:40+00:00")


def test_import_refuses_an_undeclared_interrupted_recording_or_a_stale_index(tmp_path):
    folder, interim, usb = finalized_visit(tmp_path)
    (folder / "meas1").mkdir()
    (folder / "meas1" / "raw.bin").write_bytes(b"x")
    copy = after.backup(folder, interim, usb, datetime(2027, 1, 1, tzinfo=timezone.utc))
    with pytest.raises(sessions.ImportErrorVisit, match="fail their manifest"):
        sessions.import_visit(copy["destination"], tmp_path / "o", tmp_path / "i")
    index = json.loads((folder / "session_index.json").read_text("utf-8"))
    (folder / "session_index_2.json").write_text(json.dumps(
        {**index, "interrupted_recordings": ["meas1"], "cuff_log_sha256": "0" * 64}),
        encoding="utf-8")
    copy = after.backup(folder, interim, usb, datetime(2027, 1, 2, tzinfo=timezone.utc))
    with pytest.raises(sessions.ImportErrorVisit, match="session_index_2.json"):
        sessions.import_visit(copy["destination"], tmp_path / "o", tmp_path / "i")


def test_the_cuff_log_is_rebuilt_from_the_journal_after_a_crash(small):
    base, folder, v = small
    journal = folder / "session_journal.jsonl"
    whole = journal.read_bytes()
    lines = whole.splitlines(keepends=True)
    # The app died while it wrote the label of E02: that attempt is open again.
    at = max(n for n, line in enumerate(lines) if json.loads(line)["type"] == "labelled")
    journal.write_bytes(b"".join(lines[:at]) + lines[at][:25])
    left = after.left_open(folder, CONFIG)
    assert (left.key, left.phase, left.t0_s) == ("E02", "M0", 642.0)
    with pytest.raises(after.FinalizeError, match="E02 .* paper form"):
        after.rebuild(folder, CONFIG)
    with pytest.raises(after.FinalizeError, match="code of the person"):
        after.rebuild(folder, CONFIG, after.paper_answer("120/80 66"))
    # A log typed by hand meanwhile is not taken for the one of the app.
    (folder / "cuff_log.csv").write_text(after.cuff_log_text(v.cuff_log_rows()[:1]), "utf-8")
    # Not even through a correction, which would lock a log without E02.
    note = [{"event_id": "E01", "column": "note", "new": "n"}]
    for step in (lambda: after.lock_cuff_log(folder),
                 lambda: after.correct_cuff_log(folder, "x", "NV1", "NV2", note, CONFIG),
                 lambda: after.correct_cuff_log(folder, "x", "NV1", "NV2")):
        with pytest.raises(after.FinalizeError, match="rebuild it from the journal"):
            step()
    assert after.locked_sha(folder) is None
    after.rebuild(folder, CONFIG, after.paper_answer("120/80 66"), "NV2")
    assert after.read_rows(folder / "cuff_log.csv") == v.cuff_log_rows()
    (typed,) = folder.glob("cuff_log.csv.*.old")               # kept, under another name
    assert len(after.read_rows(typed)) == 1
    entries = read_journal(folder)
    assert [e["type"] for e in entries[-3:]] == ["journal_reopened", "labelled",
                                                "outputs_written"]
    assert entries[-2]["paper_form"] == "NV2" and entries[-1]["rebuilt"]
    after.lock_cuff_log(folder)
    with pytest.raises(after.FinalizeError, match="nothing to rebuild"):
        after.rebuild(folder, CONFIG)
    # No result on paper: the inflation stays out of the log and is listed.
    for name in ("cuff_log.csv", "exceptions.json"):
        (folder / name).unlink()
    journal.write_bytes(b"".join(lines[:at]))
    after.rebuild(folder, CONFIG, {"abort": "no result on paper", "inflated": True}, "NV2")
    assert [r["event_id"] for r in after.read_rows(folder / "cuff_log.csv")] == ["E01"]
    assert json.loads((folder / "exceptions.json").read_text("utf-8"))[0]["key"] == "E02"


def test_the_outputs_are_never_written_with_an_attempt_open(tmp_path):
    v = Visit("SUB009", "S002", CONFIG)
    v.start(0.0)
    v.recording_started("meas1", 0.0)
    v.device_session(1, 0.0)
    v.open("M0", 1.0)
    v.device_event(1, 0, 10.0)
    with pytest.raises(after.FinalizeError, match="attempt E01 must be closed"):
        after.write_outputs(tmp_path, v)
    assert list(tmp_path.iterdir()) == []
    v.label("no_result", 60.0)
    assert after.write_outputs(tmp_path, v)["cuff_rows"] == 1


def test_labels_come_from_the_first_valid_attempt():
    rows = [cuff_row("E01", "M0", 0, status="no_result"), cuff_row("E02", "M0", 1),
            cuff_row("E03", "M0", 2, repeat_of="E01", reason="no_result", status="no_result"),
            cuff_row("E04", "M0", 3, repeat_of="E03", reason="no_result"),
            cuff_row("E05", "M1", 4, status="no_result")]
    assert after.labels_from(rows) == {"E01": "E04", "E02": "E02", "E05": None}


def test_a_correction_that_moves_a_label_is_traced(tmp_path):
    """E01 has a reading and E02 repeats it for a motion. Calling E01 no_result after the
    signals were seen makes E02 the label: allowed, but on the record as such."""
    base, folder, _ = short_visit(tmp_path, repeat=True)
    after.rebuild(folder, CONFIG)
    outs, first = finish(base, folder)
    assert first["label_changes"] == [] and after.labels_from(
        after.read_rows(folder / "cuff_log.csv")) == {"E01": "E01"}
    after.correct_cuff_log(folder, "phiếu ghi máy không ra số", "NV1", "NV2", [
        {"event_id": "E01", "column": name, "new": value} for name, value in (
            ("status", "no_result"), ("sbp_mmhg", ""), ("dbp_mmhg", ""),
            ("pulse_rate_bpm", ""))], CONFIG)
    (change,) = after.label_changes(folder)
    assert (change["slot"], change["old"], change["new"], change["index_revision"],
            change["after_ingest"]) == ("E01", "E01", "E02", 1, True)
    outs, second = finish(base, folder, seconds=5)
    assert second["label_changes"] == [change]
    (counted,) = correction_counts([first, second])
    assert counted["values"] == counted["after_an_ingest"] == 4
    assert counted["columns"] == ["dbp_mmhg", "pulse_rate_bpm", "sbp_mmhg", "status"]
    assert counted["label_changes"] == [change]
    assert "120" not in json.dumps(counted)                    # no reading is copied
    report = (after.report(folder, base / "interim", outs) / "report.html").read_text("utf-8")
    assert "nhãn: E01: E01 → E02." in report and "<td>NV2</td>" in report


def test_a_correction_after_an_ingest_without_an_index_is_counted(small):
    """The app stopped between the ingest and its index: the feature tables were there to
    be read, so the correction counts as made after an ingest (decided 2026-12-24)."""
    base, folder, _ = small
    after.rebuild(folder, CONFIG)
    after.lock_cuff_log(folder)

    def correct(value):
        after.correct_cuff_log(folder, "phiếu ghi số khác", "NV1", "NV2", [
            {"event_id": "E01", "column": "sbp_mmhg", "new": value}], CONFIG)
        return after.corrections(folder)[-1]
    first = correct(121)
    assert first["after_ingest"] is False and first["index_revision"] is None
    outs = after.ingest(folder, base / "interim", DEVICE_CONFIG)
    started = [e for e in read_journal(folder) if e["type"] == "ingest_started"]
    assert [e["folder"] for e in started] == [outs[0].parent.name]
    second = correct(122)
    assert second["after_ingest"] is True and second["index_revision"] is None
    _, index = finish(base, folder, seconds=5)
    (counted,) = correction_counts([index])
    assert (counted["values"], counted["after_an_ingest"]) == (2, 1)


def test_an_ingest_refused_before_its_first_table_is_none(small):
    base, folder, _ = small
    after.rebuild(folder, CONFIG)
    with pytest.raises(after.FinalizeError, match="not locked"):
        after.ingest(folder, base / "interim", DEVICE_CONFIG)
    assert all(e["type"] != "ingest_started" for e in read_journal(folder))


def test_the_arms_are_compared_on_saved_readings_only(tmp_path):
    """A power cut between the ``interarm`` line and the label of the left arm: the
    comparison of the journal is of a reading that the paper form may not have."""
    def cut_visit(name, paper):
        folder = prep.allocate(tmp_path / name, "SUB001", "S001",
                               {"pilot": False, "participant": PERSON})
        v = Visit("SUB001", "S001", CONFIG)
        v.start(0.0)
        for t, sbp in ((0.0, 120), (200.0, 135)):
            v.open("SCREEN", t)
            v.label("valid", t + 60, sbp=sbp, dbp=80)
        assert [e["type"] for e in v.journal[-2:]] == ["interarm", "labelled"]
        write_journal(folder, v.journal[:-1])
        after.rebuild(folder, CONFIG, paper, "NV2")
        return after.visit_facts(folder)["interarm"]
    none = cut_visit("a", {"abort": "no result on paper", "inflated": True})
    assert none is None
    other = cut_visit("b", after.paper_answer("126/82"))
    assert (other["left"], other["sbp_difference_mmhg"], other["interarm_diff"]) == (
        [126, 82], 6, False)


def events_folder(tmp_path):
    """meas1 holds MCU sessions 7 then 3, meas2 session 5; codes of ordinals 0 to 9."""
    codes = {7: (1, 2, 1, 4, 2, 1, 2), 3: (4, 1, 2, 1, 2), 5: (1, 2, 1, 2)}
    for name, mcu_sessions in (("meas1", (7, 3)), ("meas2", (5,))):
        (tmp_path / name).mkdir()
        (tmp_path / name / "session_manifest.json").write_text("{}")
        (tmp_path / name / "decode.json").write_text(json.dumps({"sessions": [
            {"session_id": s, "events": [{"event_ordinal": n, "data": [code]}
                                         for n, code in enumerate(codes[s])]}
            for s in mcu_sessions]}))
    return tmp_path


def event_rows():
    # The end of E02 was pressed late, after the phase mark of M1 (ordinals 4 and 3).
    return [cuff_row("E01", "M0", 0, 1, recording="meas1", session=7),
            cuff_row("E02", "M0", 2, 4, recording="meas1", session=7),
            cuff_row("E03", "M1", 5, 6, mark=3, recording="meas1", session=7),
            cuff_row("E04", "M2", 1, 2, mark=0, recording="meas1", session=3),
            cuff_row("E05", "M0", 0, recording="meas2", session=5),
            cuff_row("E06", "M0", 2, 3, recording="meas2", session=5)]


@pytest.mark.parametrize("change, wrong", [
    ({}, []),
    # The events of two attempts swapped: each reading would get the other's signal.
    ({0: (0, None, 2, 4), 1: (1, None, 0, 1)}, ["E02"]),
    ({4: (4, None, 2, 3), 5: (5, None, 0, 1)}, ["E06"]),
    ({1: (1, None, 2, 1)}, ["E02"]),             # a cuff end before its t0 (and used twice)
    ({3: (3, 0, 3, 2)}, ["E04"]),                # the same in another MCU session
    ({2: (2, 3, 2, 4)}, ["E03"]),                # a phase mark after its t0
])
def test_events_follow_the_order_of_the_attempts(tmp_path, change, wrong):
    folder, rows = events_folder(tmp_path), event_rows()
    for n, (_, mark, t0, end) in change.items():
        rows[n].update(phase_mark_event_ordinal="" if mark is None else mark,
                       t0_event_ordinal=t0, cuff_end_event_ordinal=end)
    text = after._parse(after.cuff_log_text(rows))
    problems = after._order_problems(folder, text, {
        name: after._decode(folder / name) for name in ("meas1", "meas2")})
    assert [p.split(" ")[0] for p in problems] == wrong
    assert after.reconcile(folder, after._parse(after.cuff_log_text(event_rows()))) == []


def seen_live(line, ordinal, key=None, recording="meas1", session=7, **fields):
    return {"type": line, "ordinal": ordinal, "key": key, "recording": recording,
            "device_session_id": session, **fields}


@pytest.mark.parametrize("row, column, ordinal, journal, wrong", [
    (1, "t0_event_ordinal", 2, [seen_live("t0", 2, "E02")], None),
    # Given to no attempt, the button pressed twice, say: a correction may use it.
    (1, "t0_event_ordinal", 2, [seen_live("t0_outside_attempt", 2)], None),
    # Withdrawn: "t0 nhầm" with a reason.
    (0, "t0_event_ordinal", 0, [seen_live("t0", 0, "E01"),
                                {"type": "false_t0", "key": "E01", "ordinal": 0,
                                 "reason": "pressed by mistake"}],
     "was withdrawn or refused"),
    # Of an attempt that was cancelled and so has no row.
    (1, "t0_event_ordinal", 2, [seen_live("t0", 0, "E01"), seen_live("t0", 2, "E09")],
     "was given to E09"),
    # Refused live: pressed after a stop, an MCU restart or the result.
    *((0, "t0_event_ordinal", 0, [seen_live(line, 0, "E01")], "was withdrawn or refused")
      for line in ("t0_after_stop", "t0_after_restart", "t0_after_result")),
    # The same ordinal of another MCU session or recording says nothing.
    (1, "t0_event_ordinal", 2, [seen_live("t0", 2, "E09", session=9),
                                seen_live("t0", 2, "E09", recording="meas2")], None),
    (1, "cuff_end_event_ordinal", 4, [seen_live("cuff_end", 4, "E09")], "was given to E09"),
    (1, "cuff_end_event_ordinal", 4, [seen_live("cuff_end", 4, "E02")], None),
    # A packet of code 4 does not say which button sent it; the journal does.
    (2, "phase_mark_event_ordinal", 3, [seen_live("mark_event", 3, kind="motion")],
     "was given to motion"),
    (2, "phase_mark_event_ordinal", 3, [seen_live("mark_event", 3, kind="phase_M2")],
     "was given to phase_M2"),
    (2, "phase_mark_event_ordinal", 3, [seen_live("mark_event", 3, kind="phase_M1")], None),
    (2, "phase_mark_event_ordinal", 3, [seen_live("unmatched_mark", 3)], None),
])
def test_the_events_of_the_log_agree_with_what_the_app_saw(tmp_path, row, column, ordinal,
                                                          journal, wrong):
    folder = events_folder(tmp_path)
    write_journal(folder, journal)
    rows = after._parse(after.cuff_log_text(event_rows()))
    assert rows[row][column] == str(ordinal)
    problems = after.reconcile(folder, rows)
    if wrong is None:
        assert problems == []
    else:
        (problem,) = problems
        assert problem.startswith(f"{rows[row]['event_id']} (meas1): {column} {ordinal} ")
        assert wrong in problem


def test_a_correction_cannot_bring_back_a_withdrawn_t0(tmp_path):
    """E01: t0 pressed by mistake (ordinal 0), pressed again (1), cuff end (2). E02: t0 (3),
    then cancelled, so it has no row in the log. Both other t0 have the right code and keep
    the order of the rows, but the reading of E01 is not theirs."""
    folder = tmp_path / "raw" / "SUB009" / "S002"
    folder.mkdir(parents=True)
    make_recording(folder, SessionSpec(duration_s=66, events=(
        (1, 20.0), (1, 30.0), (2, 40.0), (1, 62.0))), "meas1")
    (folder / "visit.json").write_text(json.dumps(
        {"subject_id": None, "session_id": None, "pilot": False}), encoding="utf-8")
    v = Visit("SUB009", "S002", CONFIG)
    v.start(0.0)
    v.recording_started("meas1", 0.0)
    v.device_session(1, 0.0)
    v.open("M0", 1.0)
    v.device_event(1, 0, 20.0)
    v.false_t0(22.0, "the button was touched")
    v.device_event(1, 1, 30.0)
    v.device_event(2, 2, 40.0)
    v.result_shown(41.0)
    v.label("valid", 45.0, sbp=120, dbp=80, pulse=66)
    v.open("M0", 180.0)
    v.device_event(1, 3, 185.0)
    v.abort(190.0, "cuff tuột", inflated=True)
    write_journal(folder, v.journal)
    after.rebuild(folder, CONFIG)
    after.lock_cuff_log(folder)
    before = (folder / "cuff_log.csv").read_bytes()
    for new, end, why in ((0, "2", "was withdrawn or refused"), (3, "", "was given to E02")):
        with pytest.raises(after.FinalizeError, match=why):
            after.correct_cuff_log(folder, "nhầm số", "NV1", "NV2", [
                {"event_id": "E01", "column": "t0_event_ordinal", "new": new},
                {"event_id": "E01", "column": "cuff_end_event_ordinal", "new": end}], CONFIG)
        assert (folder / "cuff_log.csv").read_bytes() == before


def test_mcu_sessions_and_recordings_never_go_back(tmp_path):
    folder = events_folder(tmp_path)

    def order(*names):
        rows = {r["event_id"]: r for r in after._parse(after.cuff_log_text(event_rows()))}
        return after.reconcile(folder, [rows[n] for n in names])
    assert order("E01", "E04", "E05") == []
    for names in (("E04", "E01"), ("E05", "E01"), ("E06", "E05"), ("E01", "E04", "E02")):
        (problem,) = order(*names)
        assert problem.startswith(names[-1]) and "order of the attempts" in problem
    # An interrupted recording has no list of its MCU sessions: none is returned to.
    (folder / "meas1" / "session_manifest.json").unlink()
    (folder / "meas1" / "decode.json").unlink()
    write_journal(folder, [{"type": "recording_interrupted", "recording": "meas1"}])
    assert order("E04", "E01", "E05") == [] and order("E01", "E04", "E05") == []
    for names in (("E01", "E04", "E02"), ("E05", "E01")):
        assert len(order(*names)) == 1


def test_a_lost_or_damaged_cuff_log_comes_back_from_the_journal(small):
    base, folder, _ = small
    after.rebuild(folder, CONFIG)
    after.lock_cuff_log(folder)
    log = folder / "cuff_log.csv"
    digest = after.correct_cuff_log(folder, "phiếu ghi 121", "NV1", "NV2", [
        {"event_id": "E01", "column": "sbp_mmhg", "new": 121}], CONFIG)
    whole = log.read_bytes()
    for damage in (b"\x00" * len(whole), whole[:100], None):
        if damage is None:
            log.unlink()
        else:
            log.write_bytes(damage)
            assert after.status(folder)["changed_outside"]
            with pytest.raises(after.FinalizeError, match="changed outside the app"):
                after.lock_cuff_log(folder)
        assert not after.status(folder)["cuff_log_locked"]
        assert after.rebuild(folder, CONFIG)["cuff_rows"] == 2
        assert log.read_bytes() == whole and after.lock_cuff_log(folder) == digest
        for old in folder.glob("*.old"):
            old.unlink()
    assert len(after.corrections(folder)) == 1


def test_paper_answers():
    assert after.paper_answer("120/80 66") == {"status": "valid", "sbp": 120, "dbp": 80,
                                               "pulse": 66}
    assert after.paper_answer(" 118 / 77 ")["pulse"] is None
    assert after.paper_answer("no_result") == {"status": "no_result"}
    for text in ("", "120", "120-80", "valid", "120/80/66"):
        with pytest.raises(after.FinalizeError, match="cannot read"):
            after.paper_answer(text)


def test_the_finalizer_command(small, monkeypatch, capsys):
    from scripts import finalize_session

    base, folder, _ = small

    def command(*words):
        monkeypatch.setattr("sys.argv", ["finalize_session.py", "--visit", str(folder),
                                         "--interim-root", str(base / "interim"), *words])
        finalize_session.main()
        return json.loads(capsys.readouterr().out)
    assert command("rebuild") == {"cuff_rows": 2}
    command("lock")
    signed = ("--reason", "phiếu ghi 121", "--by", "NV1", "--checked-by", "NV2")
    with pytest.raises(after.FinalizeError, match="a second person"):
        command("correct", "--event", "E01", "--set", "sbp_mmhg=121", *signed[:4])
    command("correct", "--event", "E01", "--set", "sbp_mmhg=121", "pulse_rate_bpm=70", *signed)
    command("correct", "--event", "visit", "--set", "pilot=1", *signed)
    assert command("status")["corrections"] == 3
    done = command("ingest")
    assert done["cuffs"] == 2 and done["index_revision"] == 1
    report = (Path(done["report"]) / "report.html").read_text(encoding="utf-8")
    assert "phiếu ghi 121" in report and "NV1" in report
    for words in (("correct", "--event", "E01"), ("correct", "--set", "pilot=1"),
                  ("correct", "--hand-edit", "--event", "E01"), ("rebuild", "--no-paper-result")):
        with pytest.raises(SystemExit):
            command(*words)


def test_locking_twice_changes_nothing(visit):
    _, folder = visit
    digest = after.lock_cuff_log(folder)
    lines = len(read_journal(folder))
    assert after.lock_cuff_log(folder) == digest and len(read_journal(folder)) == lines


def test_a_broken_recording_stops_the_finalizer_but_an_interrupted_one_does_not(tmp_path):
    folder = tmp_path / "raw" / "SUB001" / "S001"
    (folder / "meas1").mkdir(parents=True)
    (folder / "meas1" / "raw.bin").write_bytes(b"x")       # interrupted: no manifest
    assert after.verify(folder) == {"meas1": after.INTERRUPTED}
    (folder / "meas2").mkdir()
    (folder / "meas2" / "session_manifest.json").write_text("{}", encoding="utf-8")
    checked = after.verify(folder)
    assert checked["meas2"] not in (None, after.INTERRUPTED)
