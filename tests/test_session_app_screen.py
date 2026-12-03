"""Screens of the session app without the window (SYNTHETIC demo device)."""

import json
from pathlib import Path

import pytest

from scripts import session_app
from software.device import session_ingest as si
from software.session_app.visit import Visit, VisitError

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "configs/session_app/session_app_v1.json").read_text(
    encoding="utf-8"))


class ClockedDemo(session_app.DemoLink):
    """The demo link with a clock the test sets."""

    def __init__(self, folder, name="demo"):
        super().__init__(folder, minutes=12, name=name)
        self.t = 0.0

    def now(self):
        return self.t


class ClockedCore(session_app.SessionCore):
    def now(self):
        return getattr(self, "t", 0.0)


def run_to(core, t):
    core.t = core.link.t = t
    return core.tick()


@pytest.fixture
def core(tmp_path):
    visit = Visit("SYN_DEMO", "S002", CONFIG)
    c = ClockedCore(visit, tmp_path, "demo", CONFIG)
    c.attach(ClockedDemo(tmp_path), "meas")
    return c


def cuff(core, t, **kw):
    core.open_attempt("M0", planned_t0_s=t + 1, **kw)
    core.link.board_t0()
    run_to(core, t + 1)
    core.cuff_end()
    run_to(core, t + 50)


def test_a_short_session_writes_journal_and_a_cuff_log_the_ingest_reads(core, tmp_path):
    run_to(core, 1.0)
    assert core.visit.device_session_id == 1
    # E01: motion seen before t0 (its mark comes back as code 4 first), t0, end, label.
    core.open_attempt("M0", planned_t0_s=3.0)
    assert core.mark("motion") is True
    run_to(core, 2.0)
    assert core.visit.attempt("E01").motion
    core.link.board_t0()
    run_to(core, 3.0)
    core.cuff_end()
    run_to(core, 60.0)
    assert core.act("label", "valid", sbp=121, dbp=79) == []
    run_to(core, 100.0)
    with pytest.raises(VisitError, match="rest at least"):
        core.open_attempt("M0", repeat_of="E01", repeat_reason="observed_motion")
    run_to(core, 200.0)
    cuff(core, 200.0, repeat_of="E01", repeat_reason="observed_motion")
    core.act("label", "valid", sbp=118, dbp=77)
    status, rows = core.finish()
    assert status == "demo stopped" and rows == 2
    cuffs = si.read_cuff_log(tmp_path / "cuff_log.csv", "demo")
    # Event ordinals of the demo device: 0 motion mark, 1 t0, 2 cuff_end, 3 t0, 4 end.
    assert [(c["event_id"], c["t0_event_ordinal"], c["cuff_end_event_ordinal"],
             c["repeat_of_event_id"]) for c in cuffs] == [
        ("E01", 1, 2, None), ("E02", 3, 4, "E01")]
    journal = [json.loads(line) for line in
               (tmp_path / "session_journal.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(journal) == len(core.visit.journal)
    assert journal[-1]["type"] == "outputs_written"
    assert any(e["type"] == "cuff_end_requested" for e in journal)
    assert json.loads((tmp_path / "exceptions.json").read_text(encoding="utf-8")) == []
    assert (tmp_path / "raw_demo.bin").stat().st_size > 0
    with pytest.raises(FileExistsError):
        session_app.SessionCore(core.visit, tmp_path, "demo", CONFIG)


def test_one_visit_clock_and_journal_across_recordings(core, tmp_path):
    run_to(core, 1.0)
    cuff(core, 1.0)
    core.act("label", "valid", sbp=120, dbp=80)
    first = core.link.recording
    core.link.stop()
    core.attach(ClockedDemo(tmp_path, name="demo2"), "meas")
    run_to(core, 200.0)                         # the rest counts across recordings
    cuff(core, 200.0)
    core.act("label", "valid", sbp=119, dbp=79)
    rows = core.visit.cuff_log_rows(pilot=0)
    assert [r["recording"] for r in rows] == [first, "demo2"]
    assert core.recordings == ["demo", "demo2"]


def test_the_window_builds(core):
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    root.withdraw()
    try:
        session_app.build_window(core, root)
        for _ in range(3):
            root.update()
    finally:
        root.destroy()


def test_start_session_checks_the_choices(tmp_path):
    with pytest.raises(ValueError, match="preparation screen"):
        session_app.start_session("participant", output=tmp_path / "a")
    with pytest.raises(ValueError, match="needs a serial port"):
        session_app.start_session("bringup", output=tmp_path / "b")
    with pytest.raises(ValueError, match="metadata file not found"):
        session_app.start_session("bringup", port="COM9", metadata=tmp_path / "none.json",
                                  output=tmp_path / "c")
    with pytest.raises(ValueError, match="data/raw"):
        session_app.start_session("demo", output=ROOT / "data/raw/SUB999/S001")
    assert not any((tmp_path / n).exists() for n in "abc")
    core = session_app.start_session("demo", "S002", demo_minutes=1,
                                     output=tmp_path / "demo")
    assert core.visit.session_id == "S002" and core.link.demo
    assert (tmp_path / "demo" / "session_journal.jsonl").exists()
    core.finish()
    assert isinstance(session_app.serial_ports(), list)


def test_participant_start_is_refused_while_values_are_missing():
    with pytest.raises(ValueError, match="chưa mở"):
        session_app.start_participant({"operator": "A", "monitor": "B"})


def test_the_start_screen_builds_and_starts_a_demo(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    root.withdraw()
    monkeypatch.setattr(session_app, "SETTINGS", tmp_path / "settings.json")
    chosen = []
    try:
        frame = session_app.build_start_screen(root, chosen.append)
        root.update()
        buttons = [w for row in frame.winfo_children() for w in
                   ([row] + list(row.winfo_children()))
                   if "text" in w.keys() and str(w.cget("text")) == "Bắt đầu"]
        buttons[0].invoke()
        assert chosen == [{"mode": "demo", "session": "S001", "m0_only": False}]
        assert json.loads((tmp_path / "settings.json").read_text())["mode"] == "demo"
    finally:
        root.destroy()


def test_rule_messages_have_operator_wording():
    v = Visit("SYN_DEMO", "S002", CONFIG)
    v.open("M0", 0.0)
    with pytest.raises(VisitError) as exc:
        v.open("M0", 1.0)
    assert session_app.vietnamese(str(exc.value)) == (
        "Lượt E01 vẫn đang mở: lưu nhãn hoặc hủy lượt đó trước khi bắt đầu lượt mới.")
    assert session_app.vietnamese("rest at least 120 s between inflations (40 s so far)") \
        == "Phải nghỉ ít nhất 120 s giữa hai lần bơm (mới được 40 s)."
    assert session_app.vietnamese("something new") == "something new"
    import re
    source = (ROOT / "software/session_app/visit.py").read_text(encoding="utf-8")
    refusals = re.findall(r'_refuse\(now, f?"([^"]+)"\)', source)
    assert refusals
    for text in refusals:
        sample = re.sub(r"\{[^}]+\}", "X", text)
        assert session_app.vietnamese(sample) != sample or "must be one of" in sample, sample


def test_a_busy_port_is_reported_before_anything_starts(tmp_path, monkeypatch):
    import scripts.packet_logger as logger

    def busy(name, baudrate, **kw):
        raise logger.__builtins__["PermissionError"](13, "Access is denied.")

    monkeypatch.setattr(logger, "open_serial", busy)
    meta = tmp_path / "meta.json"
    meta.write_text("{}")
    with pytest.raises(ValueError, match="đang bị một chương trình khác giữ"):
        session_app.start_session("bringup", port="COM4", metadata=meta,
                                  output=tmp_path / "x")
    assert not (tmp_path / "x").exists()


def test_a_trial_can_be_dropped_but_only_under_runs_session_app(tmp_path):
    import uuid

    core = session_app.start_session("demo", demo_minutes=1, output=tmp_path / "t")
    with pytest.raises(ValueError, match="Chỉ bỏ được"):
        core.discard()
    core.finish()
    folder = ROOT / "runs/session_app" / f"test_discard_{uuid.uuid4().hex}"
    core = session_app.start_session("demo", demo_minutes=1, output=folder)
    assert folder.exists()
    assert core.discard() == "demo stopped"
    assert not folder.exists()


def test_recovery_asks_open_recordings_to_stop(tmp_path):
    (tmp_path / "meas1").mkdir()
    (tmp_path / "meas2").mkdir()
    (tmp_path / "meas2" / "session_manifest.json").write_text("{}")
    assert session_app.recover(tmp_path) == ["meas1"]
    assert (tmp_path / "stop_meas1").exists() and not (tmp_path / "stop_meas2").exists()


def test_other_screens_build(tmp_path, core):
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    root.withdraw()
    try:
        session_app.build_prepare_screen(tk.Toplevel(root), lambda options: None)
        visit = tmp_path / "SUB001" / "S001"
        visit.mkdir(parents=True)
        (visit / "visit.json").write_text(json.dumps({"subject_id": "SUB001",
                                                      "session_id": "S001"}))
        session_app.build_after_screen(tk.Toplevel(root), visit, CONFIG)
        session_app.build_sessions_window(root)
        # The recording window with the calibration panel of a calibration recording.
        cal = ClockedCore(Visit("SYN_DEMO", "S001", CONFIG), tmp_path / "c", "demo", CONFIG) \
            if (tmp_path / "c").mkdir() is None else None
        cal.attach(ClockedDemo(tmp_path / "c"), "cal")
        session_app.build_window(cal, tk.Toplevel(root))
        for _ in range(3):
            root.update()
    finally:
        root.destroy()


def test_stop_reason_and_readjust_go_through_act(core):
    core.act("stop_visit")
    core.act("stop_reason", reason="dizzy, monitored 15 min, recovered")
    assert core.visit.journal[-1]["type"] == "stop_reason"
    v = Visit("SYN_DEMO", "S002", CONFIG)
    c2 = ClockedCore.__new__(ClockedCore)
    c2.visit, c2.journal_file, c2.written = v, None, 0
    c2.flush = lambda: None
    c2.act("start_readjust", evidence={"decision": "eligible"})
    assert v.led_readjusted


def test_calibration_scores_only_a_frozen_window_after_the_sent_codes(tmp_path):
    from software.session_app import led

    cal_core = ClockedCore(Visit("SYN_DEMO", "S001", CONFIG), tmp_path, "demo", CONFIG)
    cal_core.attach(ClockedDemo(tmp_path), "cal")
    with pytest.raises(led.LedError, match="10 s"):
        cal_core.measure_calibration()                 # nothing sent, nothing frozen
    cal_core.send_calibration_codes()
    with pytest.raises(led.LedError):
        cal_core.measure_calibration()                 # the chip has not reported yet
    full = {c: led.Reading(50.0, 0, 0, 10.0) for c in led.COLORS}
    cal_core.link.read = lambda: b""                  # no stream: the test sets the state
    cal_core.live.led = led.lock_codes(cal_core.calibration.codes)
    cal_core.calibration_readings = lambda: full
    run_to(cal_core, 1.0)
    assert cal_core.cal_snapshot is full
    assert cal_core.measure_calibration() is None      # all in range: done
    assert cal_core.calibration_lock()["outside_dc_range"] == []


def test_participant_start_creates_the_visit_and_a_calibration_recording(tmp_path,
                                                                        monkeypatch):
    from software.session_app import prep

    fw = tmp_path / "fw.json"
    build = {"env": "esp32s3_devkitc_all_real_fifo", "app_version": "e35208a",
             "elf_sha256": "3a" * 32, "idf_version": "5.5.3",
             "commit": "e35208a37fcb6e63e07133783be4bec1e0cd9deb"}
    fw.write_text(json.dumps({"builds": [build]}), encoding="utf-8")
    cfg = json.loads(json.dumps(CONFIG))
    cfg["participant"].update(approved_protocol_version="v0.3", staff=["NV1", "NV2"],
                              cuff_device_model="Model X", spo2_adc_rge=3, boards=["B01"],
                              research_firmware=str(fw))
    cfg["paths"] = {"raw_root": str(tmp_path / "raw"), "interim_root": str(tmp_path / "i")}
    started = []

    class FakeLogger:
        demo = False
        journal = None

        def __init__(self, recording_dir, port, metadata, duration_s, subject=None,
                     session=None):
            started.append((Path(recording_dir).name, json.loads(
                Path(metadata).read_text(encoding="utf-8")), subject, session))
            self.recording = Path(recording_dir).name

    monkeypatch.setattr(session_app, "check_port", lambda port: None)
    monkeypatch.setattr(session_app, "LoggerLink", FakeLogger)
    answers = ["met"] * len(prep.checklist(cfg))
    options = {"operator": "NV1", "monitor": "NV2", "subject": "SUB001", "session": "S001",
               "board": "B01", "build": 0, "room_temp_c": 25.0, "answers": answers,
               "port": "COM4"}
    core = session_app.start_participant(options, cfg)
    folder = tmp_path / "raw" / "SUB001" / "S001"
    assert core.folder == folder and (folder / "visit.json").is_file()
    name, meta, subject, session = started[0]
    assert name == "cal1" and meta["ppg_led_lock"] is None and subject == "SUB001"
    assert meta["firmware_version"] == "e35208a" and meta["device_id"] == "B01"
    journal = [json.loads(line) for line in
               (folder / "session_journal.jsonl").read_text(encoding="utf-8").splitlines()]
    prep_entry = next(e for e in journal if e["type"] == "preparation")
    assert prep_entry["operator"] == "NV1" and len(prep_entry["checklist"]["items"]) == \
        len(answers)
    assert core.visit.require_led_lock and core.kind == "cal"
    with pytest.raises(prep.PrepError, match="khôi phục"):
        session_app.start_participant(options, cfg)          # the same visit again
