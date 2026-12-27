"""Screens of the session app without the window (SYNTHETIC demo device)."""

import ast
import json
import re
import time
from collections import deque
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from scripts import session_app
from software.device import session_ingest as si
from software.session_app import prep
from software.session_app.live import ECG_MV_PER_CODE
from software.session_app.visit import NeedsConfirmation, Visit, VisitError
from tests.device_fixtures import cuff_row, latency_files, write_cuff_log

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "configs/session_app/session_app_v2.json").read_text(
    encoding="utf-8"))


class ClockedDemo(session_app.DemoLink):
    """The demo link with a clock the test sets."""

    def __init__(self, folder, name="demo"):
        super().__init__(folder, minutes=5, name=name)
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


def valid(core, sbp, dbp):
    core.act("result_shown")
    return core.act("label", "valid", sbp=sbp, dbp=dbp, pulse=66)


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
    assert valid(core, 121, 79) == []
    # The device time of the events reaches the visit (motion window, SAP section 2).
    first = core.visit.attempt("E01")
    assert 0 < first.t0_us - first.motion_us <= 60_000_000
    run_to(core, 100.0)
    with pytest.raises(VisitError, match="rest at least"):
        core.open_attempt("M0", repeat_of="E01", repeat_reason="observed_motion")
    run_to(core, 200.0)
    cuff(core, 200.0, repeat_of="E01", repeat_reason="observed_motion")
    valid(core, 118, 77)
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
    valid(core, 120, 80)
    first = core.link.recording
    core.link.stop()
    core.attach(ClockedDemo(tmp_path, name="demo2"), "meas")
    run_to(core, 200.0)                         # the rest counts across recordings
    cuff(core, 200.0)
    valid(core, 119, 79)
    rows = core.visit.cuff_log_rows()
    assert [r["recording"] for r in rows] == [first, "demo2"]
    assert core.recordings == ["demo", "demo2"]


def kinds(core):
    return [e["type"] for e in core.visit.journal]


def test_nothing_is_sent_once_the_recording_is_asked_to_stop(core):
    # The manifest holds the hash of the inbox: a late line would break the recording.
    run_to(core, 1.0)
    core.open_attempt("M0", planned_t0_s=2.0)
    core.link.board_t0()
    run_to(core, 2.0)
    sent = core.link.lines
    core.stop_recording("operator")
    core.stop_recording("operator")              # pressed twice: one line in the journal
    assert kinds(core).count("recording_stop_requested") == 1
    assert not core.takes_commands()
    for step in (lambda: core.mark("event", event_type="ho"), core.cuff_end,
                 lambda: core.send({"cmd": "ping"}, "test"),
                 lambda: core.open_attempt("M0")):
        with pytest.raises(VisitError, match="takes no more commands"):
            step()
    core.mode = "participant"                    # the device check pings on its own
    run_to(core, 10.0)
    assert core.link.lines == sent and core.ping_line is None
    # The press itself counts, a mark that could not go does not stay waiting.
    assert "cuff_end_requested" in kinds(core) and core.visit.marks == []
    assert core.visit.attempt("E01").deflated_s == 2.0
    # A new recording takes commands again.
    core.mode = "demo"
    valid(core, 120, 80)
    core.attach(ClockedDemo(core.folder, name="demo2"), "meas")
    assert core.takes_commands()


def test_a_logger_that_ended_by_itself_gets_no_more_commands(core):
    # Its last line in commands_sent.jsonl comes before the manifest hashes the inbox.
    run_to(core, 1.0)
    core.link.journal = SimpleNamespace(read=lambda: [{"event": "closed"}])
    assert core.takes_commands()
    run_to(core, 2.0)
    assert core.link.alive() and not core.takes_commands()
    with pytest.raises(VisitError, match="takes no more commands"):
        core.open_attempt("M0")
    assert core.visit.attempts == []


def test_a_visit_does_not_end_with_an_attempt_open(core, tmp_path):
    run_to(core, 1.0)
    core.open_attempt("M0", planned_t0_s=2.0)
    core.link.board_t0()
    run_to(core, 2.0)
    with pytest.raises(VisitError, match="attempt E01 must be closed"):
        core.finish()
    assert core.takes_commands() and not (tmp_path / "cuff_log.csv").exists()
    core.cuff_end()
    run_to(core, 50.0)
    valid(core, 120, 80)
    assert core.finish() == ("demo stopped", 1)


def test_no_new_recording_after_a_stop(core):
    core.act("stop_visit")
    with pytest.raises(VisitError, match="the session was stopped"):
        session_app.start_recording(core, "meas", None)


def widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from widgets(child)


@pytest.fixture
def root():
    """A hidden Tk window; the test is skipped only where there is no display."""
    tk = pytest.importorskip("tkinter")
    for attempt in range(5):
        try:
            window = tk.Tk()
            break
        except tk.TclError as exc:
            if "display" in str(exc):
                pytest.skip(str(exc))
            # Windows now and then fails to read the Tcl files while other tests run.
            if attempt == 4:
                raise
            time.sleep(0.2)
    window.withdraw()
    yield window
    window.destroy()


def test_the_window_builds_and_the_stop_button_fits_a_small_screen(core, root):
    session_app.build_window(core, root)
    for _ in range(3):
        root.update()
    # 1366 x 768 is the smallest screen (spec section 3); about 70 px go to the
    # title bar and the task bar.
    columns = [w for w in root.winfo_children() if w.pack_info()["side"] == "left"]
    assert len(columns) == 2
    assert max(w.winfo_reqheight() for w in columns) <= 768 - 70
    assert sum(w.winfo_reqwidth() for w in root.winfo_children()) <= 1366
    stop = next(w for w in columns[1].winfo_children() if "text" in w.keys())
    assert stop.cget("text") == "DỪNG BUỔI"


def test_every_reminder_fits_a_small_screen(core, root, monkeypatch):
    session_app.build_window(core, root)
    monkeypatch.setattr(core.visit, "reminders",
                        lambda now: [(kind, 118) for kind in session_app.REMINDERS])
    for _ in range(30):
        root.update()
        time.sleep(0.02)
        shown = [str(w.cget("text")) for w in widgets(root) if "text" in w.keys()]
        if any("NHẮC: MCU đã khởi động lại" in text for text in shown):
            break
    else:
        pytest.fail("the reminders were never drawn")
    assert sum(w.winfo_reqwidth() for w in root.winfo_children()) <= 1366


def test_typed_values_go_with_a_cancelled_attempt(core, root, monkeypatch):
    from tkinter import messagebox, simpledialog

    monkeypatch.setattr(simpledialog, "askstring", lambda *a, **k: "cuff tuột")
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: False)
    session_app.build_window(core, root)
    found = {str(w.cget("text")): w for w in widgets(root) if "text" in w.keys()}
    entry = {name: found[name].master.winfo_children()[1] for name in ("SBP", "Mạch")}
    core.open_attempt("M0")
    root.update()
    entry["SBP"].insert(0, "118")
    entry["Mạch"].insert(0, "66")
    found["Hủy lượt (không nhãn)"].invoke()
    assert core.visit.open_attempt is None
    assert [e.get() for e in entry.values()] == ["", ""]
    # Closed by any other way than the two buttons: the next redraw clears them.
    core.open_attempt("M0")
    redraw(root)
    entry["SBP"].insert(0, "121")
    redraw(root)
    assert entry["SBP"].get() == "121"
    core.visit.device_session(1, 1.0)
    core.visit.device_session(2, 2.0)
    redraw(root)                                 # still open: its cuff may have run
    assert core.visit.open_attempt is not None and entry["SBP"].get() == "121"
    core.act("abort", reason="MCU restart", inflated=False)
    redraw(root)
    assert entry["SBP"].get() == ""


def test_the_ecg_line_is_red_while_no_qrs_shows(core, root):
    session_app.build_window(core, root)
    line = next(w for w in widgets(root) if w.winfo_class() == "Label"
                and "12 bold" in str(w.cget("font")) and w.cget("text") == ""
                and w.winfo_manager())
    plain = line.cget("background")
    core.live.feed = lambda chunk: []          # the demo device would refill the buffer
    core.live.fs_hz[0xE1] = 512.0

    def shown(mv, seconds=1.5):                # the ECG is measured once per second
        core.live.buffers[0xE1] = deque(mv / ECG_MV_PER_CODE, maxlen=5120)
        core.t = core.link.t = core.now() + seconds
        redraw(root)
        return line.cget("text"), line.cget("background")
    noise = np.random.default_rng(1227).normal(0, 0.04, 5120)
    text, background = shown(6.3 + noise)
    assert "KHÔNG THẤY QRS" in text and background == "#b00020"
    text, background = shown(np.full(5120, -41.0) + noise)
    assert "tuột điện cực" in text and background == "#b00020"
    t = np.arange(5120) / 512.0
    beats = sum(np.exp(-0.5 * ((t - r) / 0.012) ** 2) for r in np.arange(0.4, 10, 0.8))
    assert shown(6.3 + 0.6 * beats + noise) == ("", plain)
    assert core.visit.open_attempt is None     # a light only: it opens and blocks nothing


def test_text_of_the_ecg_line():
    text = session_app.ecg_light_text
    assert text(False, 0.02, 0.15) == (
        "ECG: KHÔNG THẤY QRS (nhịp cao 0.02 mV, cần từ 0.15 mV). "
        "Kiểm điện cực và đầu bấm cáp")
    assert "nhịp cao 0.14 mV, cần từ 0.15 mV" in text(False, 0.1499, 0.15)
    # At the limit, above it, or when the size cannot be judged: nothing.
    assert [text(False, mv, 0.15) for mv in (0.15, 0.6, None)] == [""] * 3
    # An electrode off says why there is no QRS either: one message, not two.
    assert text(True, 0.02, 0.15) == text(True, None, 0.15) == (
        "ECG: có thể tuột điện cực (10 s gần nhất)")


def redraw(root):                      # the window redraws every 50 ms
    root.after(120, root.quit)
    root.mainloop()


@pytest.fixture
def window(core, root, monkeypatch):
    """The recording window with E01 inflating: its buttons and label fields, and what
    the dialogs said."""
    from tkinter import messagebox, simpledialog

    said = []
    for name in ("showwarning", "showinfo"):
        monkeypatch.setattr(messagebox, name, lambda title, text, **k: said.append(text))
    monkeypatch.setattr(simpledialog, "askstring", lambda *a, **k: "theo dõi 15 phút, ổn")
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: True)
    session_app.build_window(core, root)
    found = {str(w.cget("text")): w for w in widgets(root) if "text" in w.keys()}
    entry = {name: found[name].master.winfo_children()[1] for name in ("SBP", "DBP", "Mạch")}
    run_to(core, 1.0)
    core.open_attempt("M0", planned_t0_s=2.0)
    core.link.board_t0()
    run_to(core, 2.0)
    return SimpleNamespace(button=lambda text: found[text], entry=entry, said=said)


def fill(entry, *texts):
    for field, text in zip(entry.values(), texts):
        field.delete(0, "end")
        field.insert(0, text)


def test_the_stop_button_ends_the_recording_and_leaves_the_cuff_to_be_closed(core, root,
                                                                             window):
    window.button("DỪNG BUỔI").invoke()
    assert core.visit.stopped and not core.takes_commands()
    assert [k for k in kinds(core) if "stop" in k] == [
        "visit_stopped", "stop_reason", "recording_stop_requested"]
    redraw(root)
    assert str(window.button("Bắt đầu lượt").cget("state")) == "disabled"
    # The cuff that was inflating: its end and its result are still written down.
    for text in ("CUFF XẢ XONG", "Máy đã ra kết quả"):
        window.button(text).invoke()
    assert window.said[-1].startswith("Logger đã dừng")          # no mark can go
    first = core.visit.attempt("E01")
    assert first.deflated_s is not None and first.result_shown_s is not None
    window.button("Kết thúc ghi").invoke()
    assert window.said[-1].startswith("Lượt E01 vẫn đang mở") and root.winfo_exists()
    fill(window.entry, "124", "79", "70")
    window.button("Lưu nhãn").invoke()
    (row,) = core.visit.cuff_log_rows()
    assert (row["safety_stop"], row["sbp_mmhg"]) == ("1", "124")


def test_a_dangerous_reading_stops_the_visit_before_a_typing_error_is_mended(core, window):
    fill(window.entry, "185", "90", "6O")
    window.button("Lưu nhãn").invoke()
    assert "185/90" in core.visit.stopped and not core.takes_commands()
    # The procedure first, then what is wrong with the label; the typing is kept.
    assert "Buổi đo đã dừng" in window.said[0] and "185/90" in window.said[0]
    assert window.said[-1] == "Mạch phải là số nguyên, hoặc để trống."
    assert core.visit.open_attempt.key == "E01" and window.entry["SBP"].get() == "185"
    fill(window.entry, "185", "90", "60")
    before = len(window.said)
    window.button("Lưu nhãn").invoke()
    assert core.visit.open_attempt is None and window.said[before:] == []
    (row,) = core.visit.cuff_log_rows()
    assert (row["sbp_mmhg"], row["pulse_rate_bpm"], row["safety_stop"]) == ("185", "60", "1")


def test_an_unlikely_reading_is_asked_about_and_kept_on_yes(core, window):
    window.button("Máy đã ra kết quả").invoke()
    fill(window.entry, "150", "85", "20")
    window.button("Lưu nhãn").invoke()
    # 140/90 is told once, before the question about the pulse; the label is saved on yes.
    assert len(window.said) == 1 and "không làm M1, M2" in window.said[0].replace("\n", " ")
    assert core.visit.open_attempt is None and not core.visit.stopped
    assert core.visit.maneuvers_skipped() and window.entry["SBP"].get() == ""


def test_a_no_about_the_pulse_does_not_hold_back_the_stop(core, window, monkeypatch):
    """205/85 with pulse 200: Yes to the blood pressure, No to the pulse, which has to be
    typed again. The visit has stopped by then (decided 2026-12-24)."""
    from tkinter import messagebox

    asked, answers = [], [True, False]

    def ask(title, text, **kw):
        asked.append(text)
        return answers.pop(0)
    monkeypatch.setattr(messagebox, "askyesno", ask)
    fill(window.entry, "205", "85", "200")
    window.button("Lưu nhãn").invoke()
    assert "SBP." in asked[0] and "mạch" not in asked[0] and "Còn thiếu" not in asked[0]
    assert "mạch" in asked[1] and "SBP" not in asked[1]
    assert "205/85" in core.visit.stopped and "Buổi đo đã dừng" in window.said[0]
    assert core.visit.open_attempt.key == "E01" and window.entry["Mạch"].get() == "200"
    fill(window.entry, "205", "85", "100")
    answers[:] = [True]
    window.button("Lưu nhãn").invoke()
    assert core.visit.open_attempt is None and answers == []
    (row,) = core.visit.cuff_log_rows()
    assert (row["sbp_mmhg"], row["pulse_rate_bpm"], row["safety_stop"]) == ("205", "100", "1")


def test_a_result_is_saved_after_an_mcu_restart_before_its_t0(core, window):
    """The t0 packet was lost with the restart, the cuff ran: the operator can still save
    185/90, and it stops the visit."""
    core.act("abort", reason="test", inflated=False)
    run_to(core, 130.0)
    core.open_attempt("M0", planned_t0_s=131.0)
    core.visit.device_session(99, 131.0)
    kind, key = core.visit.reminders(132.0)[0]
    text = session_app.reminder_text(kind, key)
    assert "MCU đã khởi động lại" in text and "E02" in text
    fill(window.entry, "185", "90", "70")
    window.button("Lưu nhãn").invoke()
    assert "185/90" in core.visit.stopped and core.visit.open_attempt is None
    assert core.visit.exceptions()[-1]["why"] == "no_t0"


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


def test_the_start_screen_builds_and_starts_a_demo(tmp_path, root, monkeypatch):
    monkeypatch.setattr(session_app, "SETTINGS", tmp_path / "settings.json")
    chosen = []
    frame = session_app.build_start_screen(root, chosen.append)
    root.update()
    buttons = [w for row in frame.winfo_children() for w in
               ([row] + list(row.winfo_children()))
               if "text" in w.keys() and str(w.cget("text")) == "Bắt đầu"]
    buttons[0].invoke()
    assert chosen == [{"mode": "demo", "session": "S001", "m0_only": False}]
    assert json.loads((tmp_path / "settings.json").read_text())["mode"] == "demo"


def refusals():
    """Every message of ``Visit._refuse``, with X for each value put into it."""
    tree = ast.parse((ROOT / "software/session_app/visit.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "_refuse":
            text = node.args[1]
            parts = text.values if isinstance(text, ast.JoinedStr) else [text]
            yield "".join(p.value if isinstance(p, ast.Constant) else "X" for p in parts)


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
    texts = list(refusals())
    assert len(texts) > 40
    assert [t for t in texts if session_app.vietnamese(t) == t] == []
    assert session_app.vietnamese("rest at least 300 s between M1 and M2 (40 s left)") \
        == "Phải nghỉ ít nhất 300 s giữa M1 và M2 (còn 40 s)."
    assert session_app.vietnamese("M2 comes after the 2 M0 attempts").startswith(
        "M2 chỉ bắt đầu sau 2 lượt M0")
    assert session_app.vietnamese("M1 needs an M0 reading, to judge 140/90").startswith(
        "Chưa có số đo M0 nào")
    # Messages of the screen itself.
    source = (ROOT / "scripts/session_app.py").read_text(encoding="utf-8")
    own = [re.sub(r"\{[^}]*\}", "E01", t) for t in re.findall(
        r'raise VisitError\(f?"([^"]+)"\)', source)]
    assert len(own) == 3 and [t for t in own if session_app.vietnamese(t) == t] == []
    # The reason of an automatic stop, shown in the stop dialog.
    v.label("valid", 60.0, sbp=182, dbp=100)
    assert session_app.vietnamese(v.stopped).startswith("Số đo 182/100 ở lượt E01 chạm")
    w = Visit("SYN_DEMO", "S002", CONFIG)
    w.open("M0", 0.0)
    w.label("device_error", 60.0)
    assert session_app.vietnamese(w.stopped) == "Máy cuff báo lỗi ở lượt E01."


def test_reminders_and_questions_are_in_the_operator_language():
    source = (ROOT / "software/session_app/visit.py").read_text(encoding="utf-8")
    kinds = set(re.findall(r'out\.append\(\("(\w+)"', source))
    assert kinds == set(session_app.REMINDERS)
    assert session_app.reminder_text("cuff_in_s", -12) == "trễ giờ bấm cuff 12 s"
    assert "còn 90 s" in session_app.reminder_text("m2_rest_s_left", 90)
    text = session_app.confirm_text(NeedsConfirmation(["sbp_mmhg"],
                                                      ["pulse_rate_bpm", "result_shown"]))
    assert "Ngoài khoảng thường gặp: SBP." in text
    assert "Còn thiếu: mạch, giờ ra kết quả" in text
    assert "Ngoài khoảng" not in session_app.confirm_text(NeedsConfirmation([], ["pulse_rate_bpm"]))
    v = Visit("SYN_DEMO", "S001", CONFIG)
    for n, (sbp, dbp) in enumerate(((131, 80), (119, 78))):
        v.open("SCREEN", 200.0 * n)
        v.label("valid", 200.0 * n + 60, sbp=sbp, dbp=dbp)
    text = session_app.interarm_text(v.interarm())
    assert "Tay phải 131/80, tay trái 119/78 mmHg: tâm thu chênh 12 mmHg" in text
    assert "không phải chẩn đoán" in text


def test_measured_rates_warn_outside_the_tolerances_only():
    line, warning = session_app.rate_text({0xE1: 512.03, 0xF1: 199.5, 0xF2: 200.4}, CONFIG)
    assert line == "Tốc độ đo được (mẫu/s): ECG 512.03 (+0.01 %)   PPG 199.50 (-0.25 %)"
    assert warning == ""
    _, warning = session_app.rate_text({0xE1: 512.6, 0xF1: 193.0}, CONFIG)
    assert warning == "TỐC ĐỘ LẤY MẪU LỆCH: ECG, PPG"
    assert session_app.rate_text({}, CONFIG) == ("", "")


def test_the_device_clock_beside_the_checked_time_span():
    # SAP v1 endpoint 15: windows of 30 s wholly inside [602.04; 4202.04) s.
    ingest = json.loads((session_app.REPO / prep.INGEST_CONFIG).read_text("utf-8"))

    def text(seconds):
        return session_app.checked_span_text(round(seconds * 1e6), ingest)
    assert text(500) == ("Đồng hồ thiết bị 8.3 phút: chờ 132 s nữa rồi mới bấm cuff "
                         "(miền thời gian đã kiểm)")
    assert "chờ 0 s" in text(632.03) and "còn 60 phút" in text(632.04)
    assert "còn 0 phút" in text(4202.04) and "đã qua" in text(4202.05)


def test_typed_participant_fields():
    texts = {"age": "23", "sex": "nữ", "hand": "cả hai", "arm": "27,5", "cuff": " M "}
    fields = session_app.participant_fields(texts)
    assert prep.participant_record(CONFIG, fields) == {
        "age_years": 23, "sex": "female", "handedness": "both",
        "arm_circumference_cm": 27.5, "cuff_size": "M"}
    for change, message in (({"age": "17"}, "tuổi"), ({"age": "23,5"}, "tuổi"),
                            ({"age": "hai ba"}, "tuổi phải là một số"), ({"age": ""}, "tuổi"),
                            ({"sex": ""}, "giới tính"), ({"hand": ""}, "tay thuận"),
                            ({"arm": "275"}, "chu vi"), ({"arm": ""}, "chu vi"),
                            ({"cuff": " "}, "cỡ vòng bít")):
        with pytest.raises(prep.PrepError, match=message):
            prep.participant_record(CONFIG, session_app.participant_fields(
                {**texts, **change}))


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


def test_finalizer_messages_reach_the_operator_in_vietnamese():
    for message, start in (
            ("a reason is needed", "Cần ghi lý do"),
            ("E01 (meas1): recording has no readable decode.json (declare it interrupted if "
             "its logger was killed); E02 (meas1): recording has no readable decode.json "
             "(declare it interrupted if its logger was killed)",
             "E01 (meas1): bản ghi không có decode.json đọc được"),
            ("cuff_log.csv was changed outside the app: record the change with its reason, or "
             "rebuild the file from the journal", "cuff_log.csv khác với bản"),
            ("E01: DBP must be below SBP", "E01: DBP phải nhỏ hơn SBP"),
            ("a second person must compare the change with the paper form: their code is "
             "needed", "Cần một người thứ hai đối chiếu với phiếu giấy"),
            ("E02 (meas1): its events do not follow the order of the attempts",
             "E02 (meas1): số thứ tự sự kiện không theo đúng thứ tự các lượt đo"),
            ("the app stopped before it wrote cuff_log.csv: rebuild it from the journal first",
             "Ứng dụng tắt trước khi viết cuff_log.csv")):
        text = session_app.vietnamese(message)
        assert text.startswith(start) and "recording" not in text and "change" not in text
    assert session_app.vietnamese("something new; twice") == "something new; twice"


def test_wrong_events_are_named_in_vietnamese():
    text = session_app.vietnamese(
        "E01 (meas1): t0_event_ordinal 0 was withdrawn or refused during the visit; "
        "E03 (meas1): phase_mark_event_ordinal 4 was given to motion during the visit")
    first, second = text.split("; ")
    assert first == ("E01 (meas1): sự kiện số 0 (t0_event_ordinal) là một t0 đã bị đánh dấu "
                     "nhầm hoặc không được nhận trong buổi đo, không dùng cho lượt này được.")
    assert second == ("E03 (meas1): sự kiện số 4 (phase_mark_event_ordinal) trong buổi đo "
                      "thuộc về motion, không dùng cho lượt này được.")


def test_recovery_asks_open_recordings_to_stop(tmp_path):
    (tmp_path / "meas1").mkdir()
    (tmp_path / "meas2").mkdir()
    (tmp_path / "meas2" / "session_manifest.json").write_text("{}")
    assert session_app.recover(tmp_path) == ["meas1"]
    assert (tmp_path / "stop_meas1").exists() and not (tmp_path / "stop_meas2").exists()


def test_other_screens_build(tmp_path, core, root):
    from tkinter import Toplevel

    session_app.build_prepare_screen(Toplevel(root), lambda options: None)
    visit = tmp_path / "SUB001" / "S001"
    visit.mkdir(parents=True)
    (visit / "visit.json").write_text(json.dumps({"subject_id": "SUB001",
                                                  "session_id": "S001"}))
    session_app.build_after_screen(Toplevel(root), visit, CONFIG)
    write_cuff_log(visit / "cuff_log.csv", [cuff_row("E01", "M0", 0, recording="meas1")],
                   v2=True)
    messages = []
    box = session_app.build_correction_window(Toplevel(root), visit, CONFIG, messages.append)
    assert box["choice"].get() == "E01 M0" and box["fields"]["sbp_mmhg"].get() == "120"
    box["choice"].set(session_app.WHOLE_VISIT)
    assert list(box["fields"]) == ["pilot", "led_readjusted"]
    session_app.build_sessions_window(root)
    # The recording window with the calibration panel of a calibration recording.
    (tmp_path / "c").mkdir()
    cal = ClockedCore(Visit("SYN_DEMO", "S001", CONFIG), tmp_path / "c", "demo", CONFIG)
    cal.attach(ClockedDemo(tmp_path / "c"), "cal")
    session_app.build_window(cal, Toplevel(root))
    for _ in range(3):
        root.update()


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
    fw = tmp_path / "fw.json"
    build = {"env": "esp32s3_devkitc_all_real_fifo", "app_version": "e35208a",
             "elf_sha256": "3a" * 32, "idf_version": "5.5.3",
             "commit": "e35208a37fcb6e63e07133783be4bec1e0cd9deb"}
    fw.write_text(json.dumps({"builds": [build]}), encoding="utf-8")
    cfg = json.loads(json.dumps(CONFIG))
    cfg["participant"].update(approved_protocol_version="v0.3", staff=["NV1", "NV2"],
                              cuff_device_model="Model X", spo2_adc_rge=3, boards=["B01"],
                              research_firmware=str(fw),
                              ethics_approval={"number": "12/QD", "date": "2026-12-01"})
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
    with pytest.raises(ValueError, match="độ trễ L của ECG"):   # no PAT without L
        session_app.start_participant({}, cfg)
    template, ingest = latency_files(tmp_path)
    monkeypatch.setattr(prep, "TEMPLATE", template)
    monkeypatch.setattr(prep, "INGEST_CONFIG", ingest)
    monkeypatch.setattr(session_app, "TEMPLATE", template)
    answers = ["met"] * len(prep.checklist(cfg))
    options = {"operator": "NV1", "monitor": "NV2", "subject": "SUB001", "session": "S001",
               "board": "B01", "build": 0, "room_temp_c": 25.0, "answers": answers,
               "port": "COM4"}
    folder = tmp_path / "raw" / "SUB001" / "S001"
    person = {"age_years": 23, "sex": "male", "handedness": "right",
              "arm_circumference_cm": 28.0, "cuff_size": "M"}
    # Pilot or not, and the participant fields, are asked for before anything is made.
    with pytest.raises(prep.PrepError, match="pilot hay thu chính"):
        session_app.start_participant({**options, "participant": person}, cfg)
    with pytest.raises(prep.PrepError, match="tuổi"):
        session_app.start_participant({**options, "pilot": True}, cfg)
    assert not folder.exists()
    options.update(pilot=True, participant=person)
    core = session_app.start_participant(options, cfg)
    assert core.folder == folder
    info = json.loads((folder / "visit.json").read_text(encoding="utf-8"))
    assert info["pilot"] is True and info["participant"] == person
    assert info["app"] == cfg["version"] == "session-app-v2"
    name, meta, subject, session = started[0]
    assert name == "cal1" and meta["ppg_led_lock"] is None and subject == "SUB001"
    assert meta["channels"]["0xE1"]["latency_l_us"] == 32_900
    assert meta["firmware_version"] == "e35208a" and meta["device_id"] == "B01"
    journal = [json.loads(line) for line in
               (folder / "session_journal.jsonl").read_text(encoding="utf-8").splitlines()]
    prep_entry = next(e for e in journal if e["type"] == "preparation")
    assert prep_entry["operator"] == "NV1" and len(prep_entry["checklist"]["items"]) == \
        len(answers)
    assert core.visit.require_led_lock and core.kind == "cal"
    assert core.visit.pilot and core.visit.require_ecg_check
    with pytest.raises(prep.PrepError, match="khôi phục"):
        session_app.start_participant(options, cfg)          # the same visit again
    # Session 2 keeps the choice of session 1.
    raw = tmp_path / "raw"
    assert prep.pilot_choice(raw, "SUB001", "S002", True) is True
    for wrong in (False, None):
        with pytest.raises(prep.PrepError, match="ở buổi 1 ghi là pilot"):
            prep.pilot_choice(raw, "SUB001", "S002", wrong)
    with pytest.raises(prep.PrepError, match="chưa có buổi 1"):
        prep.pilot_choice(raw, "SUB002", "S002", True)
