"""Session app (docs/protocol/session_app_spec_v0.md; ``session-app-v2``).

Three modes:

- Demo: a SYNTHETIC device (software/session_app/fake_device.py) plays a stream
  and answers the marks; output under runs/session_app/.
- Bring-up: the real board on the bench with a bring-up metadata file; the logger
  (``packet_logger.py record --commands --stop-file``) runs as a child process and
  is the only writer of raw.bin; output under runs/session_app/.
- Participant: opens only when the versioned config holds every participant value
  (software/session_app/prep.py). Preparation (staff, visit, pilot or not, the
  participant fields of session 1, checklist, device check), LED calibration on a
  calibration recording in session 1, measurement
  recordings with the locked codes (sent again at every MCU restart and confirmed
  before any cuff), paced breathing sound, then the finalizer
  (software/session_app/after.py). Output under data/raw/SUB###/S00n/.

The rules are those of software/session_app/visit.py; one visit clock runs across
all recordings of the visit. Every step goes to ``session_journal.jsonl`` as it
happens. Nothing is overwritten.

    python scripts/session_app.py              (start screen)
    python scripts/session_app.py --demo
    python scripts/session_app.py --port COM5 --metadata <bring-up metadata.json>
"""

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from software.device.features import load_config as load_feature_config  # noqa: E402
from software.device.session_index import RECORDING  # noqa: E402
from software.session_app import led as ledcal  # noqa: E402
from software.session_app import prep  # noqa: E402
from software.session_app.commands import CommandJournal, InboxWriter  # noqa: E402
from software.session_app.live import LiveStream, display_points, y_limits  # noqa: E402
from software.session_app.visit import (  # noqa: E402
    PHASES,
    REPEAT_REASONS,
    SCREEN,
    NeedsConfirmation,
    Visit,
    VisitError,
)

APP_VERSION = "session-app-v2"
CONFIG = REPO / "configs/session_app/session_app_v2.json"
TEMPLATE = REPO / prep.TEMPLATE
RUNS = REPO / "runs/session_app"
MAX_READ = 1 << 20          # bytes of raw.bin read per tick, so a backlog never blocks Tk
CONSOLE_KEEP = 200          # logger console lines kept for the screen
SILENT_S = 5.0              # no byte for this long: say so (a pulled cable)
# Operator wording of the rule messages of software/session_app/visit.py (which
# stay English, like the rest of the code and the journal).
VIETNAMESE = (
    (r"attempt (\w+) is still open",
     r"Lượt \1 vẫn đang mở: lưu nhãn hoặc hủy lượt đó trước khi bắt đầu lượt mới."),
    (r"the session was stopped", "Buổi đo đã dừng."),
    (r"(\S+) was stopped", r"Nghiệm pháp \1 đã dừng."),
    (r"(\S+) is not done in this session.*",
     r"Buổi này không làm \1 (chỉ đo M0, hoặc trung bình M0 từ 140/90 trở lên)."),
    (r"rest at least (\S+) s between inflations \((\S+) s so far\)",
     r"Phải nghỉ ít nhất \1 s giữa hai lần bơm (mới được \2 s)."),
    (r"inflation cap (\S+) reached", r"Đã đủ trần \1 lần bơm của buổi."),
    (r"screening inflations only in session 1", "Đo hai tay khi sàng lọc chỉ có ở buổi 1."),
    (r"both screening inflations are done", "Đã đo đủ hai lần sàng lọc."),
    (r"screening inflations are not repeated", "Lần đo sàng lọc không đo lại."),
    (r"screening \(both arms\) comes before M0 in session 1",
     "Buổi 1: đo hai tay khi sàng lọc trước, rồi mới tới M0."),
    (r"repeats only at M0, before M1 or M2 starts",
     "Chỉ đo lại M0, và phải trước khi bắt đầu nghiệm pháp M1 hay M2."),
    (r"(\S+) comes after the (\S+) M0 attempts",
     r"\1 chỉ bắt đầu sau \2 lượt M0, kể cả khi đã dừng M1."),
    (r"(\S+) needs an M0 reading, to judge 140/90",
     r"Chưa có số đo M0 nào trong buổi này nên chưa xét được ngưỡng 140/90: không làm \1. "
     r"Đo lại M0 nếu còn lượt."),
    (r"M2 comes after M1", "M2 chỉ bắt đầu sau M1."),
    (r"M1 comes before M2", "Đã bắt đầu M2 thì không làm M1 nữa."),
    (r"rest at least (\S+) s between M1 and M2 \((\S+) s left\)",
     r"Phải nghỉ ít nhất \1 s giữa M1 và M2 (còn \2 s)."),
    (r"(\S+) is already done", r"\1 đã làm xong trong buổi này."),
    (r"the R wave was not checked in this recording",
     "Chưa xem sóng R của bản ghi này: nhìn hình ECG rồi bấm Sóng R hướng LÊN hoặc XUỐNG."),
    (r"say whether the R wave points up", "Cần nói rõ sóng R hướng lên hay hướng xuống."),
    (r"the R wave points down: check the arm leads, then look again",
     "Sóng R hướng xuống: kiểm tra dây RA và LA có bị đổi chỗ không, rồi xem lại hình. Đã "
     "kiểm dây mà sóng vẫn hướng xuống thì ghi lý do."),
    (r"the left arm was already measured", "Tay trái đã được đo rồi."),
    (r"the number read out for M2 has four digits",
     "Số đọc cho M2 phải có bốn chữ số (1000 đến 9999)."),
    (r"no M2 starting number was read out", "Chưa đọc số bắt đầu của M2."),
    (r"the final number comes after the M2 cuff has deflated",
     "Chỉ hỏi số cuối sau khi cuff của M2 đã xả xong."),
    (r"the final number must be an integer", "Số cuối phải là số nguyên."),
    (r"the visit cap of (\S+) minutes is reached",
     r"Đã chạm trần \1 phút của buổi: không mở lượt mới."),
    (r"the locked LED codes are not confirmed in this MCU session",
     "Chưa xác nhận mã LED đã khóa trong lần khởi động này của MCU: chờ đèn LED xanh."),
    (r"only M1 or M2 can be stopped on its own",
     "Chỉ dừng riêng được M1 hoặc M2; muốn dừng hết thì bấm DỪNG BUỔI."),
    (r"every (\S+) slot has its scheduled attempt.*",
     r"Các vị trí \1 đã có lượt theo lịch; muốn đo lại thì dùng nút Đo lại lượt."),
    (r"repeats only at.*", "Chỉ được đo lại ở M0."),
    (r"repeat reason must be.*", "Lý do đo lại phải là no_result hoặc observed_motion."),
    (r"(\S+) is not a labelled (\S+) attempt",
     r"\1 không phải một lượt \2 đã có nhãn (nhập mã lượt, ví dụ E01)."),
    (r"(\S+) has no board t0, so it has no cuff-log row",
     r"\1 không có t0 từ nút trên bo nên không có dòng trong nhật ký cuff: không đo lại được."),
    (r"a device error stops the session; no repeat",
     "Máy cuff lỗi thì dừng buổi, không đo lại."),
    (r"(\S+) is already repeated", r"\1 đã được đo lại rồi."),
    (r"(\S+) has a result \((\w+)\)",
     r"\1 đã có kết quả (\2), không đo lại với lý do no_result."),
    (r"no motion was marked in the (\S+) s before the t0 of (\S+)",
     r"Không có dấu cử động tới thiết bị trong \1 s trước t0 của \2, nên không đo lại vì "
     r"cử động."),
    (r"at most (\S+) repeats per session", r"Mỗi buổi đo lại tối đa \1 lần."),
    (r"no open attempt", "Chưa có lượt nào đang mở: bấm Bắt đầu lượt trước."),
    (r"no t0 to withdraw", "Lượt đang mở chưa có t0 để bỏ."),
    (r"the cuff of (\S+) inflated: its t0 stays",
     r"Lượt \1 đã có cuff xả, đã ra kết quả hoặc đã gõ số đo, tức là đã bơm thật: không bỏ "
     r"t0 được. Lưu nhãn, hoặc hủy lượt kèm lý do."),
    (r"attempt (\w+) must be closed before the visit ends",
     r"Lượt \1 vẫn đang mở: lưu nhãn hoặc hủy lượt đó, rồi mới kết thúc buổi được."),
    (r"the logger takes no more commands",
     "Logger đã dừng hoặc đang dừng nên không nhận lệnh nữa."),
    (r"a reason is needed", "Cần ghi lý do."),
    (r"say whether the cuff inflated", "Cần nói rõ cuff đã bơm hay chưa."),
    (r"mark (\S+) is still waiting for its event",
     r"Dấu \1 vẫn đang chờ sự kiện từ thiết bị: chờ vài giây rồi bấm lại."),
    (r"mark kind must be one of.*", "Loại dấu không hợp lệ."),
    (r"phase must be one of.*", "Chọn pha: SCREEN (sàng lọc), M0, M1 hoặc M2."),
    (r"status must be one of.*", "Chọn kết quả: valid, no_result hoặc device_error."),
    (r"safety rule \(a\): reading (\S+) at (\S+)",
     r"Số đo \1 ở lượt \2 chạm ngưỡng dừng buổi (tâm thu từ 180 hoặc tâm trương từ 110 mmHg)."),
    (r"cuff device error at (\S+)", r"Máy cuff báo lỗi ở lượt \1."),
    (r"wait (\S+) s after a mark whose event was not seen",
     r"Chờ \1 s: dấu trước không thấy sự kiện từ thiết bị."),
    (r"LED readjustment only in a later session", "Chỉ chỉnh lại LED ở buổi sau."),
    (r"the LED codes were already readjusted once", "Đã chỉnh lại LED một lần rồi."),
    (r"sbp_mmhg must be an integer", "SBP phải là số nguyên."),
    (r"dbp_mmhg must be an integer", "DBP phải là số nguyên."),
    (r"pulse_rate_bpm must be an integer", "Mạch phải là số nguyên, hoặc để trống."),
    (r"(\S+) must be an integer", r"\1 phải là số nguyên."),
    (r"DBP must be below SBP", "DBP phải nhỏ hơn SBP."),
    (r"only a valid result carries SBP/DBP",
     "Chỉ kết quả valid mới có SBP/DBP; với no_result hay device_error để trống hai ô."),
    (r"t0 was more than (\S+) s off the plan.*",
     r"Bấm cuff lệch kế hoạch quá \1 s: ghi vào ô Lý do lệch giờ."),
    (r"t0 is the SW1 button on the base board", "t0 là nút SW1 trên bo đế."),
    (r".*command_inbox\.jsonl not found.*",
     "Logger chưa sẵn sàng nhận lệnh. Chờ vài giây sau khi bắt đầu ghi rồi thử lại."),
    (r"invalid literal for int\(\).*", "Các ô số chỉ nhận số nguyên."),
)
EVENT_TYPES = ("ho", "nói", "chỉnh dây", "cử động khác", "khác")
# Operator wording of ``Visit.reminders``; {value} is the attempt or the seconds.
REMINDERS = {
    "close_attempt": "không bơm cuff nữa. Đóng lượt {value}: lưu nhãn nếu máy đã ra số, "
                     "không thì Hủy lượt",
    "close_after_restart": "MCU đã khởi động lại, lượt {value} không nhận t0 nữa. Cuff đã "
                           "bơm: chờ ra số rồi lưu nhãn. Chưa bơm: Hủy lượt",
    "close_after_result": "lượt {value} đã gõ số đo mà không có t0: đừng bấm t0 nữa. Lưu nhãn, "
                          "hoặc Hủy lượt",
    "press_cuff_end": "cuff của {value} đã xả xong chưa? Bấm CUFF XẢ XONG",
    "cuff_in_s": "bấm t0 rồi bấm máy cuff sau {value} s",
    "rest_s_left": "nghỉ giữa hai lần bơm, còn {value} s",
    "m2_rest_s_left": "nghỉ giữa M1 và M2, còn {value} s",
    "check_r_wave": "nhìn hình ECG rồi bấm Sóng R hướng LÊN hoặc XUỐNG (hai sóng cao gần bằng "
                    "nhau thì xét sóng đến trước)",
    "m2_final_number": "hỏi số người tham gia tính ra rồi bấm Số cuối (M2)",
    "visit_time_warning": "buổi đo sắp chạm trần thời gian",
    "visit_cap_reached": "đã chạm trần thời gian: không mở lượt mới",
}
FIELD_NAMES = {"sbp_mmhg": "SBP", "dbp_mmhg": "DBP", "pulse_rate_bpm": "mạch",
               "result_shown": "giờ ra kết quả (nút Máy đã ra kết quả)"}
ARMS = {"right": "tay phải", "left": "tay trái"}
SEX_LABELS = {"nam": "male", "nữ": "female"}
HAND_LABELS = {"phải": "right", "trái": "left", "cả hai": "both"}


# Messages of the finalizer (software/session_app/after.py) that ask the operator for
# something; the technical ones pass unchanged.
FINALIZER_VIETNAMESE = (
    (r"(\S+) was written (\S+) s ago and its logger may still be closing it: wait until "
     r"(\S+) s have passed",
     r"\1 mới được ghi cách đây \2 s, có thể logger còn đang đóng file: chờ đủ \3 s rồi khai."),
    (r"cannot read (.*): type 120/80 66, no_result or device_error",
     r"Không đọc được \1: gõ như 120/80 66, no_result hoặc device_error."),
    (r"cuff_log.csv is what the session journal says: nothing to rebuild",
     "cuff_log.csv đã đúng như nhật ký buổi: không cần dựng lại."),
    (r"(\S+ \(\S+\)): recording has no readable decode.json .*",
     r"\1: bản ghi không có decode.json đọc được. Nếu logger đã tắt đột ngột, bấm Khai bản "
     "ghi bị ngắt."),
    (r"the code of the person who records this is needed", "Cần mã của người ghi."),
    (r"a second person must compare the change with the paper form: their code is needed",
     "Cần một người thứ hai đối chiếu với phiếu giấy: ghi mã của người đó, khác mã người "
     "sửa."),
    (r"(\S+ \(\S+\)): (\w+) (\d+) was withdrawn or refused during the visit",
     r"\1: sự kiện số \3 (\2) là một t0 đã bị đánh dấu nhầm hoặc không được nhận trong buổi "
     r"đo, không dùng cho lượt này được."),
    (r"(\S+ \(\S+\)): (\w+) (\d+) was given to (\S+) during the visit",
     r"\1: sự kiện số \3 (\2) trong buổi đo thuộc về \4, không dùng cho lượt này được."),
    (r"(\S+ \(\S+\)): its events do not follow the order of the attempts",
     r"\1: số thứ tự sự kiện không theo đúng thứ tự các lượt đo. Kiểm lại số của lượt này và "
     r"lượt trước nó."),
    (r"the app stopped before it wrote cuff_log.csv.*",
     "Ứng dụng tắt trước khi viết cuff_log.csv: bấm Dựng lại nhật ký cuff trước."),
    (r"cuff_log.csv was changed outside the app.*",
     "cuff_log.csv khác với bản trong nhật ký buổi. Nếu file hỏng, bấm Dựng lại nhật ký cuff "
     "rồi sửa bằng nút Sửa nhật ký cuff. Nếu đã sửa tay, dùng finalize_session.py correct "
     "--hand-edit để ghi lại thay đổi."),
    (r"(\S+) is 0 or 1", r"\1 chỉ nhận 0 hoặc 1."),
    (r"cuff_log.csv is not locked.*",
     "Nhật ký cuff chưa khóa, hoặc đã đổi sau khi khóa: làm bước 2 trước."),
    (r"recordings fail their integrity check: (.*)",
     r"File của bản ghi không khớp mã băm lúc ghi: \1. Không ingest; lấy lại bản gốc."),
    (r"cuffs not ingested: (.*)", r"Có lượt cuff không ra khỏi bước ingest: \1."),
    (r"backup copies differ: (.*)", r"Bản sao khác bản gốc: \1. Sao lưu lại sang ổ khác."),
    (r"(\S+): DBP must be below SBP", r"\1: DBP phải nhỏ hơn SBP."),
)


def vietnamese(message):
    """The operator wording of a rule or finalizer message, or of several joined with
    "; "; unknown messages pass unchanged."""
    for pattern, text in (*VIETNAMESE, *FINALIZER_VIETNAMESE):
        if re.fullmatch(pattern, message):
            return re.sub(pattern, text, message)
    first, _, rest = message.partition("; ")
    return f"{vietnamese(first)}; {vietnamese(rest)}" if rest else message


def reminder_text(kind, value):
    if kind == "cuff_in_s" and value < 0:
        return f"trễ giờ bấm cuff {-value} s"
    return REMINDERS[kind].format(value=value)


def confirm_text(exc):
    """The question for a label outside the usual range or without a value."""
    lines = []
    if exc.fields:
        lines.append("Ngoài khoảng thường gặp: "
                     + ", ".join(FIELD_NAMES[f] for f in exc.fields) + ".")
    if exc.missing:
        lines.append("Còn thiếu: " + ", ".join(FIELD_NAMES[f] for f in exc.missing) + ".")
    return "\n".join([*lines, "", "Vẫn lưu đúng như đã nhập?"])


def interarm_text(arms):
    """What the operator tells the participant when the arms differ (protocol 4)."""
    (right_sbp, right_dbp), (left_sbp, left_dbp) = arms["right"], arms["left"]
    return (f"Tay phải {right_sbp}/{right_dbp}, tay trái {left_sbp}/{left_dbp} mmHg: tâm thu "
            f"chênh {arms['sbp_difference_mmhg']} mmHg.\n\nBáo cả hai số cho người tham gia, "
            "nói rõ đây chỉ là một lần đo, không phải chẩn đoán, và khuyên đi khám để được đo "
            "lại khi thuận tiện.\n\nVẫn đo tiếp ở tay phải.")


def rate_text(rates, config):
    """(line, warning) of the measured ECG and PPG rates beside the study rates; the
    warning is empty inside the tolerances (spec 5, a reminder only)."""
    cfg, parts, off = config["live_rate"], [], []
    for name, channels in (("ECG", (0xE1,)), ("PPG", (0xF1, 0xF2, 0xF3))):
        nominal, tolerance = (cfg[f"{name.lower()}_{key}"]
                              for key in ("sps", "tolerance_percent"))
        percents = [100.0 * (rates[c] / nominal - 1.0) for c in channels if c in rates]
        if percents:
            worst = max(percents, key=abs)
            parts.append(f"{name} {nominal * (1 + worst / 100):.2f} ({worst:+.2f} %)")
            if abs(worst) > tolerance:
                off.append(name)
    return ("Tốc độ đo được (mẫu/s): " + "   ".join(parts) if parts else "",
            f"TỐC ĐỘ LẤY MẪU LỆCH: {', '.join(off)}" if off else "")


def ecg_light_text(lead_off, size_mv, min_mv):
    """Red line under the status text (spec 6.1): an electrode off, or an ECG of the
    last 10 s without a visible QRS (``LiveStream.ecg_size_mv`` under the limit of the
    analysis, which then gives that window no PAT). Empty otherwise, also when the size
    cannot be judged. It blocks nothing and is no reason to repeat a cuff."""
    if lead_off:
        return "ECG: có thể tuột điện cực (10 s gần nhất)"
    if size_mv is not None and size_mv < min_mv:
        # Rounded down: 0.1499 must not read as the limit it misses.
        shown = math.floor(size_mv * 100) / 100
        return (f"ECG: KHÔNG THẤY QRS (nhịp cao {shown:.2f} mV, cần từ {min_mv:.2f} mV). "
                "Kiểm điện cực và đầu bấm cáp")
    return ""


def checked_span_text(device_us, ingest):
    """The clock of the MCU beside the time span over which the ECG-PPG offset was
    checked (SAP v1 endpoint 15). A reminder only: a cuff outside it is measured, and
    the ingest flags it."""
    span, window_us = ingest["checked_time_span"], ingest["window"]["primary_pre_s"] * 1e6
    wait_s = (span["start_us"] + window_us - device_us) / 1e6
    left_s = (span["end_us"] - device_us) / 1e6
    if wait_s > 0:
        text = f"chờ {wait_s:.0f} s nữa rồi mới bấm cuff (miền thời gian đã kiểm)"
    elif left_s >= 0:
        text = f"trong miền thời gian đã kiểm, còn {left_s / 60:.0f} phút"
    else:
        text = "đã qua miền thời gian đã kiểm: vẫn đo, lần cuff mang cờ"
    return f"Đồng hồ thiết bị {device_us / 60e6:.1f} phút: {text}"


def participant_fields(texts):
    """The participant fields as typed or chosen on the preparation screen; an empty
    or unknown one stays None and ``prep.participant_record`` refuses it."""
    return {"age_years": prep.whole(prep.decimal(texts["age"], "tuổi")),
            "sex": SEX_LABELS.get(texts["sex"]),
            "handedness": HAND_LABELS.get(texts["hand"]),
            "arm_circumference_cm": prep.decimal(texts["arm"], "chu vi bắp tay"),
            "cuff_size": texts["cuff"].strip()}


def sha256_text(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_config():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


# -- sources -----------------------------------------------------------------------------
class DemoLink:
    """The SYNTHETIC device of the demo mode; also keeps the bytes it played."""

    demo = True

    def __init__(self, folder, minutes, name="demo"):
        from software.session_app.fake_device import FakeDevice

        self.device = FakeDevice(duration_s=minutes * 60.0)
        self.recording = name
        self.raw = open(Path(folder) / f"raw_{name}.bin", "xb")
        self.started = time.monotonic()
        self.lines = 0
        self.journal = None

    def now(self):
        return time.monotonic() - self.started

    def read(self):
        if self.raw.closed:              # stopped: nothing more comes
            return b""
        data = self.device.read(self.now())
        self.raw.write(data)
        return data

    def send(self, entry):
        """A command: marks become event packets; others are not simulated."""
        self.lines += 1
        if entry.get("cmd") == "mark_event":
            self.device.event({"operator": 4, "cuff_end": 2}[entry["event"]], self.now())
        return self.lines

    def board_t0(self):
        self.device.event(1, self.now())

    def alive(self):
        return not self.raw.closed

    def messages(self):
        return []

    def request_stop(self):
        self.raw.close()

    def stopped(self):
        return self.raw.closed, "demo stopped"

    def stop(self):
        self.request_stop()
        return "demo stopped"


class LoggerLink:
    """``packet_logger.py record`` as a child process (spec section 3)."""

    demo = False

    def __init__(self, recording_dir, port, metadata, duration_s, subject=None,
                 session=None):
        self.recording_dir = Path(recording_dir)
        self.recording = self.recording_dir.name
        parent = self.recording_dir.parent
        self.stop_file = parent / f"stop_{self.recording}"
        command = [sys.executable, str(REPO / "scripts/packet_logger.py"), "record",
                   "--port", port, "--duration-s", str(duration_s), "--commands",
                   "--metadata", str(metadata), "--output", str(self.recording_dir),
                   "--stop-file", str(self.stop_file), "--compress-tables"]
        if subject is not None:
            command += ["--subject-id", subject, "--session-id", session]
        # The logger writes its console to a file, not to a pipe of this window:
        # if the window dies, the logger still ends normally and writes its
        # manifest (a pipe to a dead reader broke that on 2026-11-27).
        self.console = parent / f"logger_console_{self.recording}.txt"
        with open(self.console, "x", encoding="utf-8") as out:
            self.process = subprocess.Popen(
                command, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.console_offset = 0
        self.offset = 0
        self.started = time.monotonic()
        self.inbox = InboxWriter(self.recording_dir)
        self.journal = CommandJournal(self.recording_dir)

    def alive(self):
        return self.process.poll() is None

    def now(self):
        return time.monotonic() - self.started

    def read(self):
        raw = self.recording_dir / "raw.bin"
        if not raw.exists():
            return b""
        with open(raw, "rb") as handle:   # read-only, next to the logger's "xb"
            handle.seek(self.offset)
            data = handle.read(MAX_READ)
        self.offset += len(data)
        return data

    def send(self, entry):
        return self.inbox.send(entry)

    def board_t0(self):
        raise RuntimeError("t0 is the SW1 button on the base board")

    def messages(self):
        """New lines of the logger console since the last call."""
        with open(self.console, "rb") as handle:
            handle.seek(self.console_offset)
            data = handle.read()
        cut = data.rfind(b"\n") + 1      # keep a half-written line for next time
        self.console_offset += cut
        text = data[:cut].decode("utf-8", errors="replace")
        return [line.rstrip() for line in text.splitlines() if line.strip()]

    def request_stop(self):
        """Stop file (spec 3.2); the logger then drains, decodes and writes its
        manifest. ``stopped`` says when that is done."""
        if self.process.poll() is None and not self.stop_file.exists():
            self.stop_file.write_text("stop\n", encoding="utf-8")

    def stopped(self):
        """(done, text): done when the logger has exited."""
        if self.process.poll() is None:
            return False, "logger still running"
        manifest = (self.recording_dir / "session_manifest.json").exists()
        return True, (f"logger exit code {self.process.returncode}, manifest "
                      f"{'written' if manifest else 'MISSING'}")

    def stop(self, timeout=180):
        """Blocking stop (headless use)."""
        self.request_stop()
        try:
            self.process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return "logger did not stop in time"
        return self.stopped()[1]


# -- the screen without dialogs -------------------------------------------------------
class SessionCore:
    """What the screens do, without dialogs (tested headless). One visit, one
    journal, one visit clock; recordings come and go (``attach``)."""

    def __init__(self, visit, folder, mode, config, builds=(), selected_build=None):
        self.visit, self.folder, self.mode, self.config = visit, Path(folder), mode, config
        self.builds, self.selected_build = list(builds), selected_build
        self.started = time.monotonic()
        self.journal_file = open(self.folder / "session_journal.jsonl", "x",
                                 encoding="utf-8")
        self.written = 0
        self.log_lines = []
        self.link = self.live = self.tracker = self.calibration = None
        self.kind = None
        self.commands_open = False     # the logger of this recording takes commands
        self.ping_line = self.ping_ok = None
        self.next_ping_s = 0.0
        self.cal_sent = self.cal_snapshot = None
        self.readjust = None           # evidence of the first M0 window (session >= 2)
        self.effective_lock = None
        self.recordings = []
        self.finished = False
        visit.start(self.now())
        self.flush()

    def now(self):
        return time.monotonic() - self.started

    def flush(self):
        """New journal lines go to the disk itself, not only to the system's cache:
        after a power cut the finalizer rebuilds the cuff log from them."""
        if self.written == len(self.visit.journal):
            return
        for entry in self.visit.journal[self.written:]:
            self.journal_file.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self.written = len(self.visit.journal)
        self.journal_file.flush()
        os.fsync(self.journal_file.fileno())

    # -- recordings ------------------------------------------------------------------
    def attach(self, link, kind, lock=None):
        """Start following ``link`` (a new recording of ``kind`` cal or meas; demo
        and bring-up runs count as meas). ``lock``: the codes a measurement
        recording must confirm (None: not required)."""
        self.link, self.kind, self.last_data_s = link, kind, self.now()
        self.commands_open = True
        self.live = LiveStream(clock=time.monotonic,
                               rate_window_s=self.config["live_rate"]["window_s"])
        self.tracker = ledcal.LockTracker(lock) if lock is not None else None
        self.effective_lock = lock
        self.calibration = ledcal.Calibration() if kind == "cal" else None
        self.cal_sent = self.cal_snapshot = None
        self.ping_line = self.ping_ok = None
        self.recordings.append(link.recording)
        self.visit.recording_started(link.recording, self.now(), kind=kind)
        self.flush()

    def takes_commands(self):
        """False from the moment the recording is asked to stop, or its logger is known
        to have ended: a command queued after that would never be carried out (spec
        3.2). One queued just before the app learns of it is not read either; it does no
        harm, the manifest hashes only what the logger read."""
        return self.commands_open and self.link.alive()

    def need_logger(self):
        if not self.takes_commands():
            raise VisitError("the logger takes no more commands")

    def send(self, entry, why):
        self.need_logger()
        line = self.link.send(entry)
        self.visit._log("command_queued", self.now(), line=line, command=entry,
                        recording=self.link.recording, why=why)
        return line

    def stop_recording(self, why):
        """No more commands, then the logger is asked to stop. ``link.stopped`` says when
        it is done; the visit goes on without it."""
        if self.commands_open:
            self.commands_open = False
            self.visit._log("recording_stop_requested", self.now(), why=why,
                            recording=self.link.recording)
            self.flush()
        self.link.request_stop()

    def tick(self):
        now = self.now()
        data = self.link.read()
        if data:
            self.last_data_s = now
        for item in self.live.feed(data):
            if item[0] == "session":
                self.visit.device_session(item[1], now)
                if self.tracker is not None:
                    self.tracker.new_session(item[1])
                self.ping_line = self.ping_ok = None
            elif item[0] == "event":
                key = self.visit.device_event(item[1], item[2], now, t_us=item[3])
                if (item[1] == 1 and key is not None and self.readjust is None
                        and self.visit.session_number >= 2
                        and self.visit.attempt(key).phase == "M0"):
                    self.readjust = {"t0_us": item[3], "session": self.live.session_id,
                                     "key": key, "due_s": now + 2.0}
        if self.readjust is not None and "decision" not in self.readjust and \
                now >= self.readjust["due_s"]:
            # The packets up to t0 have arrived: freeze the window decision.
            evidence = self.live.readjust_evidence(self.readjust["t0_us"],
                                                   self.readjust["session"])
            self.readjust.update(evidence)
            self.visit._log("led_readjust_check", now, key=self.readjust["key"], **evidence)
        if self.link.journal is not None:
            for entry in self.link.journal.read():
                line, event = entry.get("line"), entry.get("event")
                if event == "closed":          # the capture ended, on its own maybe
                    self.commands_open = False
                if line is None:
                    continue
                self.visit.command_outcome(line, event, now, result=entry.get("result"),
                                   recording=self.link.recording)
                if self.tracker is not None:
                    self.tracker.outcome(line, event, entry.get("result"),
                                         entry.get("generation"))
                if line == self.ping_line and event in ("acked", "unknown", "expired",
                                                        "rejected", "not_sent",
                                                        "session_changed"):
                    self.ping_ok = event == "acked" and entry.get("result") == "ok"
                    if not self.ping_ok:
                        self.ping_line, self.next_ping_s = None, now + 2.0
        if self.tracker is not None and self.live.session_id is not None:
            if self.tracker.need_send and self.takes_commands():
                try:
                    self.tracker.queued(self.send(ledcal.command(self.tracker.lock),
                                                  "lock in effect at this MCU session"))
                except (FileNotFoundError, OSError):
                    pass                      # inbox not there yet: next tick
            ready = self.tracker.ready(self.live.monitor.running, self.live.monitor.state)
            self.visit.set_led_ready(ready, now, f"0xD3 and 0xD2 generation "
                                                 f"{self.tracker.acked_generation}")
        if (self.mode == "participant" and self.ping_line is None and not self.ping_ok
                and self.live.session_id is not None and now >= self.next_ping_s
                and self.takes_commands()):
            try:
                self.ping_line = self.send({"cmd": "ping"}, "device check")
            except (FileNotFoundError, OSError):
                pass
        if (self.calibration is not None and self.cal_sent is not None
                and self.cal_snapshot is None and self.cal_sent == self.calibration.codes
                and self.live.led == ledcal.lock_codes(self.calibration.codes)):
            readings = self.calibration_readings()
            if self.calibration.ready(readings):
                self.cal_snapshot = readings
                self.visit._log("led_window_frozen", now,
                                codes=dict(self.calibration.codes),
                                readings={c: vars(r) for c, r in readings.items()})
        self.visit.tick(now)
        lines = self.link.messages()
        self.log_lines = (self.log_lines + lines)[-CONSOLE_KEEP:]
        self.flush()
        return now

    def device_problems(self):
        """What keeps measurement closed in participant mode (empty otherwise)."""
        if self.mode != "participant":
            return []
        builds = [self.selected_build] if self.selected_build else self.builds
        return prep.check_device(self.live.identity, self.live.max30101_registers, builds,
                                 self.config["participant"]["spo2_adc_rge"],
                                 bool(self.ping_ok))

    def act(self, name, *args, **kwargs):
        """One visit operation at the visit time; the journal is written at once."""
        try:
            return getattr(self.visit, name)(*args, now=self.now(), **kwargs)
        finally:
            self.flush()

    def open_attempt(self, phase, **kwargs):
        self.need_logger()
        problems = self.device_problems() if phase != SCREEN else []
        if problems:
            self.visit._log("refused", self.now(), reason="device check",
                            problems=problems)
            self.flush()
            raise VisitError("thiết bị chưa đạt kiểm tra: " + "; ".join(problems))
        return self.act("open", phase, **kwargs)

    def mark(self, kind, **fields):
        """A code-4 mark: the visit queues it (one at a time), the device gets the
        command, and the visit learns the command's inbox line."""
        self.need_logger()
        mark = self.act("send_mark", kind, **fields)
        if mark is None:
            return False
        line = self.link.send({"cmd": "mark_event", "event": "operator"})
        self.act("mark_line", mark["id"], line)
        return True

    def cuff_end(self):
        self.act("request_cuff_end")       # the press counts even when no mark can go
        self.need_logger()
        self.link.send({"cmd": "mark_event", "event": "cuff_end"})

    # -- LED calibration ------------------------------------------------------------
    def calibration_readings(self):
        return {color: ledcal.Reading(w["mean_percent"], w["ceiling_samples"],
                                      w["alc_packets"], w["seconds"])
                for color, w in self.live.dc().items()}

    def send_calibration_codes(self):
        line = self.send(ledcal.command(self.calibration.codes), "LED calibration round")
        self.cal_sent, self.cal_snapshot = dict(self.calibration.codes), None
        self.visit._log("led_calibration_send", self.now(),
                        round=len(self.calibration.rounds) + 1,
                        codes=dict(self.calibration.codes), line=line)
        self.flush()
        return line

    def measure_calibration(self):
        """Score the frozen window of the codes last sent (spec 10.2, point 26)."""
        if self.cal_snapshot is None:
            raise ledcal.LedError("chưa có cửa sổ 10 s đủ sau khi chip báo đúng mã vừa gửi")
        readings = self.cal_snapshot
        proposal = self.calibration.measure(readings,
                                            ledcal.lock_codes(self.calibration.codes))
        self.cal_sent = self.cal_snapshot = None
        self.visit._log("led_calibration_round", self.now(),
                        round=len(self.calibration.rounds),
                        codes=self.calibration.rounds[-1][0],
                        readings={c: vars(r) for c, r in readings.items()},
                        next_codes=proposal)
        self.flush()
        return proposal

    def calibration_lock(self):
        lock = self.calibration.lock()
        self.visit._log("led_lock_chosen", self.now(), lock=lock,
                        rounds=len(self.calibration.rounds))
        self.flush()
        return lock

    # -- ending ----------------------------------------------------------------------
    def drain(self, rounds=50):
        """Read what is left of raw.bin (after the logger stopped) so the last
        events reach the visit."""
        for _ in range(rounds):
            before = self.live.bytes
            self.tick()
            if self.live.bytes == before:
                break

    def finish(self):
        """Headless end: stop the source, drain, then write the cuff log and the
        exceptions (new files). The journal stays open until both are written."""
        self.need_closed_attempts()
        self.stop_recording("end of the visit")
        status = self.link.stop()
        self.drain()
        return self.write_outputs(status)

    def need_closed_attempts(self):
        """The cuff log is written once: a cuff whose result was not saved would be
        missing from it for good."""
        attempt = self.visit.open_attempt
        if attempt is not None:
            raise VisitError(f"attempt {attempt.key} must be closed before the visit ends")

    def write_outputs(self, status):
        from software.session_app import after

        self.visit._log("recording_stopped", self.now(), result=status,
                        recording=self.link.recording)
        self.flush()
        # The journal keeps the text of the cuff log, so a later change is seen.
        written = after.write_outputs(self.folder, self.visit)
        self.visit._log("outputs_written", self.now(), **written)
        self.flush()
        self.journal_file.close()
        self.finished = True
        return status, written["cuff_rows"]

    def discard(self):
        """End a trial without keeping it: stop the source, then delete this run's
        folder. Only demo and bring-up runs under runs/session_app/ (spec section 2,
        point 1 keeps every byte of participant data)."""
        import shutil

        base = RUNS.resolve()
        folder = self.folder.resolve()
        if base not in folder.parents or self.mode == "participant":
            raise ValueError("Chỉ bỏ được bản thử Demo hay Bring-up trong runs/session_app/")
        status = self.link.stop()
        self.journal_file.close()
        shutil.rmtree(folder)
        return status


# -- starting -----------------------------------------------------------------------------
def serial_ports():
    """(device, description) of the serial ports Windows sees now."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return sorted((p.device, p.description or "") for p in list_ports.comports())


SETTINGS = RUNS / "settings.json"


def load_settings():
    """Last choices of this computer (port, metadata file); a convenience only."""
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(values):
    try:
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS.write_text(json.dumps(values, indent=2), encoding="utf-8")
    except OSError:
        pass


def check_port(port):
    """Open and close ``port`` once (DTR/RTS deasserted, like the logger) so a port
    held by another program is reported before anything starts."""
    from scripts.packet_logger import open_serial

    try:
        handle = open_serial(port, 115200)
    except Exception as exc:  # noqa: BLE001 - shown to the operator as is
        held = "PermissionError" in repr(exc) or "Access is denied" in str(exc)
        raise ValueError(
            f"Không mở được cổng {port}"
            + (": cổng đang bị một chương trình khác giữ (một lần ghi trước chưa dừng, "
               "trang live_viewer hay PlatformIO monitor). Đóng chương trình đó rồi thử "
               "lại." if held else f": {exc}")) from None
    handle.close()


def raw_root(config):
    return REPO / config["paths"]["raw_root"]


def interim_root(config):
    return REPO / config["paths"]["interim_root"]


def _outside_raw(folder, config):
    folder, root = Path(folder).resolve(), raw_root(config).resolve()
    if folder == root or root in folder.parents:
        raise ValueError("Demo và bring-up không ghi vào data/raw/")


def start_session(mode, session="S001", m0_only=False, port=None, metadata=None,
                  demo_minutes=15.0, output=None):
    """Demo or bring-up: make the folder, the visit and the source; returns the
    SessionCore. Participant visits start with ``start_participant``."""
    if mode not in ("demo", "bringup"):
        raise ValueError("mode is demo or bringup (participant mode starts from "
                         "the preparation screen)")
    if mode == "bringup" and (not port or metadata is None):
        raise ValueError("bring-up needs a serial port and a metadata file")
    if mode == "bringup" and not Path(metadata).is_file():
        raise ValueError(f"metadata file not found: {metadata}")
    config = load_config()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder = Path(output) if output else RUNS / f"{stamp}_{mode}"
    _outside_raw(folder, config)
    if mode == "bringup":
        check_port(port)
    folder.mkdir(parents=True, exist_ok=False)
    visit = Visit("SYN_DEMO" if mode == "demo" else "BRINGUP", session, config,
                  m0_only=m0_only)
    core = SessionCore(visit, folder, mode, config)
    if mode == "demo":
        link = DemoLink(folder, demo_minutes)
    else:
        link = LoggerLink(folder / "recording", port, metadata,
                          config["reminders_s"]["visit_cap"] + 600)
    core.attach(link, "meas")
    return core


def start_participant(options, config=None):
    """Participant visit: gate, staff, visit folder, preparation journal entry,
    then the first recording (calibration in session 1, measurement with the
    subject's lock in session 2). ``options``: subject, session, pilot (True or
    False, no default), participant (fields of ``prep.participant_record``, session 1),
    m0_only, operator, monitor, board, build (index in the research list),
    room_temp_c, answers (checklist), port."""
    config = config or load_config()
    missing = prep.participant_missing(config, REPO)
    if missing:
        raise ValueError("Chế độ người tham gia chưa mở: thiếu " + "; ".join(missing))
    prep.staff_ok(config, options["operator"], options["monitor"])
    if options["board"] not in config["participant"]["boards"]:
        raise ValueError("chọn mã bo trong danh sách")
    builds = prep.firmware_builds(config, REPO)
    build = builds[int(options.get("build", 0))]
    record = prep.checklist_record(config, sha256_text(CONFIG), options["answers"])
    root = raw_root(config)
    subject, session = options["subject"], options["session"]
    study = {"pilot": prep.pilot_choice(root, subject, session, options.get("pilot"))}
    if session == "S001":
        study["participant"] = prep.participant_record(config,
                                                       options.get("participant") or {})
    gap = prep.gap_days(root, subject) if session == "S002" else None
    lock_source = None
    if session == "S002":
        lock, path, digest = prep.session1_lock(root, subject)
        lock_source = {"metadata": str(path.relative_to(root)), "sha256": digest}
    check_port(options["port"])
    folder = prep.allocate(root, subject, session, {
        "config_version": config["version"], "config_sha256": sha256_text(CONFIG),
        "app": APP_VERSION, **study})
    visit = Visit(subject, session, config, m0_only=options.get("m0_only", False),
                  require_led_lock=True, pilot=study["pilot"], require_ecg_check=True)
    core = SessionCore(visit, folder, "participant", config, builds, build)
    visit._log("preparation", core.now(), operator=options["operator"],
               monitor=options["monitor"], board=options["board"],
               room_temp_c=options.get("room_temp_c"), firmware=build,
               config_version=config["version"], config_sha256=sha256_text(CONFIG),
               checklist=record, protocol=config["participant"][
                   "approved_protocol_version"],
               clock_local=datetime.now().astimezone().isoformat(),
               gap_days=gap, lock_source=lock_source, port=options["port"])
    if gap is not None and not prep.GAP_DAYS[0] <= gap <= prep.GAP_DAYS[1]:
        visit._log("deviation", core.now(), kind="session_gap", gap_days=gap)
    core.flush()
    core.port = options["port"]
    if session == "S001":
        start_recording(core, "cal", None)
    else:
        start_recording(core, "meas", lock)
    return core


def start_recording(core, kind, lock):
    """A new recording of the participant visit: metadata (validated), then the
    logger. ``lock`` None for a calibration recording. Never after a stop of the visit."""
    template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    visit = core.visit
    if visit.stopped:
        raise VisitError("the session was stopped")
    name = prep.next_recording(core.folder, kind)
    entry = next(e for e in visit.journal if e["type"] == "preparation")
    meta = prep.build_metadata(template, visit.subject_id, visit.session_id, lock,
                               core.selected_build, entry["board"])
    (core.folder / "metadata").mkdir(exist_ok=True)
    path = core.folder / "metadata" / f"{name}.json"
    with open(path, "x", encoding="utf-8") as handle:
        json.dump(meta, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    link = LoggerLink(core.folder / name, core.port, path,
                      core.config["reminders_s"]["visit_cap"] + 600,
                      visit.subject_id, visit.session_id)
    core.attach(link, kind, lock)
    visit._log("recording_metadata", core.now(), recording=name,
               metadata_sha256=sha256_text(path), lock=lock)
    core.flush()
    return link


# -- drawing --------------------------------------------------------------------------
def build_window(core, root, on_finished=None):  # pragma: no cover - drawing only
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk

    import matplotlib
    import numpy as np

    matplotlib.use("TkAgg")
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure

    from software.session_app import breathing

    visit = core.visit
    ingest = prep.load_json(REPO / prep.INGEST_CONFIG)
    ecg_signal, ecg_rule = load_feature_config(ingest)[0], ingest["ecg_amplitude"]
    title = {"demo": " — DEMO (SYNTHETIC)", "bringup": " — bring-up",
             "participant": " — NGƯỜI THAM GIA"}[core.mode]
    root.title(f"Buổi đo {visit.subject_id} {visit.session_id}{title}")
    root.configure(background={"demo": "#fff7d6", "bringup": "#eef3ff",
                               "participant": "#eaf7ea"}[core.mode])
    root.minsize(1366, 768)
    # Two columns of controls: one was 911 px high, so on a 768 px screen the stop
    # button lay below the edge. The stop button opens the second column.
    left, second = ttk.Frame(root, padding=6), ttk.Frame(root, padding=6)
    left.pack(side="left", fill="y")
    second.pack(side="left", fill="y")
    column = {"frame": left}
    right = ttk.Frame(root, padding=6)
    right.pack(side="right", fill="both", expand=True)
    status = tk.StringVar()
    ttk.Label(right, textvariable=status, font=("Segoe UI", 11), justify="left").pack(
        anchor="w")
    lights = tk.StringVar()
    tk.Label(right, textvariable=lights, font=("Segoe UI", 11, "bold"),
             foreground="#8a4b00").pack(anchor="w")
    # Always packed, so the graphs do not jump when the line comes and goes.
    ecg_line = tk.Label(right, text="", font=("Segoe UI", 12, "bold"), anchor="w")
    ecg_line.pack(fill="x")
    ecg_colors = {False: (ecg_line.cget("background"), "black"), True: ("#b00020", "white")}
    figure = Figure(figsize=(9, 5.5), dpi=90)
    axes = figure.subplots(4, 1, sharex=True)
    names = ("ECG", "PPG xanh", "PPG đỏ / IR", "|gia tốc|")
    lines = []
    for ax, name in zip(axes, names):
        ax.set_ylabel(name, fontsize=8)
        lines.append(ax.plot([], [], lw=0.8)[0])
    lines.append(axes[2].plot([], [], lw=0.8)[0])
    axes[-1].set_xlabel("giây (0 = bây giờ)")
    canvas = FigureCanvasTkAgg(figure, master=right)
    canvas.get_tk_widget().pack(fill="both", expand=True)
    attempt_buttons = []

    def warn(exc):
        messagebox.showwarning("Không làm được", vietnamese(str(exc)))

    def guarded(action):
        def run():
            try:
                action()
            except (RuntimeError, ValueError, OSError) as exc:
                warn(exc)      # rule, LED and preparation messages are ValueErrors
        return run

    def section(text):
        ttk.Label(column["frame"], text=text, font=("Segoe UI", 10, "bold")).pack(
            anchor="w", pady=(8, 2))

    def button(text, action, big=False, attempt=True):
        b = ttk.Button(column["frame"], text=text, command=guarded(action))
        b.pack(fill="x", ipady=6 if big else 0)
        if attempt:
            attempt_buttons.append(b)
        return b

    # -- calibration panel (participant session 1, and a readjustment) ---------------
    cal_text = tk.StringVar()
    cal_frame = ttk.LabelFrame(right, text="Chỉnh LED (protocol 6.1)", padding=6)

    def show_calibration():
        cal_frame.pack(fill="x", before=canvas.get_tk_widget())

    def cal_send():
        core.send_calibration_codes()

    def cal_measure():
        proposal = core.measure_calibration()
        if proposal is None:
            messagebox.showinfo("Chỉnh LED", "Xong các vòng chỉnh. Bấm Khóa mã.")

    def cal_lock():
        lock = core.calibration_lock()
        if not messagebox.askyesno("Khóa mã LED", f"Khóa mã {lock} cho bản ghi đo?"):
            return
        stop_recording_then(lambda: start_measurement(lock))

    ttk.Label(cal_frame, textvariable=cal_text, justify="left",
              font=("Consolas", 10)).pack(anchor="w")
    row = ttk.Frame(cal_frame)
    row.pack(anchor="w")
    for text, action in (("Gửi mã đề xuất", cal_send), ("Chấm vòng này (đủ 10 s)",
                                                         cal_measure),
                         ("Khóa mã và bắt đầu bản ghi đo", cal_lock)):
        ttk.Button(row, text=text, command=guarded(action)).pack(side="left", padx=3)

    def start_measurement(lock):
        start_recording(core, "meas", lock)
        cal_frame.pack_forget()

    # -- controls ----------------------------------------------------------------------
    section("Chuẩn bị")
    button("Bắt đầu nghỉ 10 phút", lambda: core.act("rest_started"), attempt=False)
    button("Sóng R hướng LÊN", lambda: core.act("check_ecg", True), attempt=False)

    def r_wave_down():
        text = simpledialog.askstring(
            "Sóng R hướng xuống", "Kiểm tra dây RA (cổ tay phải) và LA (cẳng tay trái) có bị "
            "đổi chỗ không, cắm lại cho đúng rồi xem hình lần nữa.\n\nChỉ khi đã kiểm dây mà "
            "sóng R vẫn hướng xuống thì ghi lý do ở đây:", parent=root)
        if text:
            core.act("check_ecg", False, reason=text)
    button("Sóng R hướng XUỐNG…", r_wave_down, attempt=False)
    section("Lượt cuff")
    phase = tk.StringVar(value=SCREEN if visit.session_number == 1 else "M0")
    ttk.Combobox(left, textvariable=phase, values=(SCREEN, *PHASES), width=8,
                 state="readonly").pack(anchor="w")
    button("Bắt đầu lượt", lambda: core.open_attempt(phase.get()))

    def no_left_arm():
        text = simpledialog.askstring("Không đo tay trái", "Lý do người tham gia nêu (không "
                                      "loại người đó):", parent=root)
        if text:
            core.act("skip_left_arm", reason=text)
    if visit.session_number == 1:
        button("Không đo tay trái (sàng lọc)", no_left_arm)
    parent, reason = tk.StringVar(), tk.StringVar(value=REPEAT_REASONS[0])
    row = ttk.Frame(left)
    row.pack(fill="x")
    ttk.Entry(row, textvariable=parent, width=6).pack(side="left")
    ttk.Combobox(row, textvariable=reason, values=REPEAT_REASONS, width=14,
                 state="readonly").pack(side="left")
    button("Đo lại lượt (chỉ M0)", lambda: core.open_attempt(
        "M0", repeat_of=parent.get().strip().upper(), repeat_reason=reason.get()))
    button("Cử động (trước t0)", lambda: core.mark("motion"))
    if core.link.demo:
        button("[demo] Nút t0 trên bo", lambda: core.link.board_t0())
    # Also after a stop: a cuff pressed before it may still have to deflate.
    button("CUFF XẢ XONG", core.cuff_end, big=True, attempt=False)
    button("Máy đã ra kết quả", lambda: core.act("result_shown"), attempt=False)

    section("Nghiệm pháp")
    pace = {"wav": None, "started": None}
    pace_text = tk.StringVar()

    def m1():
        core.mark("phase_M1")
        cfg = core.config["breathing"]
        if pace["wav"] is None:
            RUNS.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()
            path = RUNS / f"breathing_{digest[:12]}.wav"
            if not path.exists():
                breathing.make_wav(path, cfg)
            pace["wav"] = path
        error = breathing.play(pace["wav"])
        pace["started"] = core.now()
        core.visit._log("breathing_started", core.now(), wav=pace["wav"].name,
                        wav_sha256=sha256_text(pace["wav"]), error=error)
        core.flush()

    def stop_pace(why):
        if pace["started"] is not None:
            breathing.stop()
            core.visit._log("breathing_stopped", core.now(), why=why,
                            after_s=core.now() - pace["started"])
            core.flush()
            pace["started"] = None

    button("Bắt đầu thở chậm (M1) + âm thanh", m1)
    button("Ngắt âm thanh thở", lambda: stop_pace("operator"), attempt=False)
    ttk.Label(left, textvariable=pace_text, font=("Segoe UI", 12, "bold")).pack(anchor="w")

    def m2():
        number = simpledialog.askinteger("M2", "Số bắt đầu đã đọc (bốn chữ số):",
                                         parent=root)
        if number is not None:
            core.mark("phase_M2", start_number=number)
    button("Đọc số bắt đầu (M2)", m2)

    def m2_final():
        text = simpledialog.askstring("Số cuối (M2)", "Số người tham gia nói ra (để trống "
                                      "nếu không nói số nào):", parent=root)
        if text is not None:
            core.act("m2_final", int(text) if text.strip() else None)
    button("Số cuối (M2)", m2_final, attempt=False)

    def event():
        kind = simpledialog.askstring("Sự kiện", f"Loại ({', '.join(EVENT_TYPES)}):",
                                      parent=root)
        if kind:
            core.mark("event", event_type=kind)
    button("Sự kiện", event, attempt=False)

    column["frame"] = second

    def stop_now():
        core.act("stop_visit")          # latched first, the reason follows
        safety_procedure("Người vận hành dừng buổi.")
    tk.Button(second, text="DỪNG BUỔI", command=guarded(stop_now), background="#b00020",
              foreground="white", font=("Segoe UI", 12, "bold")).pack(fill="x", ipady=8)
    section("Nhãn từ máy cuff")
    result = tk.StringVar(value="valid")
    for value in ("valid", "no_result", "device_error"):
        ttk.Radiobutton(second, text=value, value=value, variable=result).pack(anchor="w")
    fields = {}
    for key, text in (("sbp", "SBP"), ("dbp", "DBP"), ("pulse", "Mạch"),
                      ("note", "Ghi chú"), ("deviation", "Lý do lệch giờ")):
        row = ttk.Frame(second)
        row.pack(fill="x")
        ttk.Label(row, text=text, width=13).pack(side="left")
        fields[key] = tk.StringVar()
        ttk.Entry(row, textvariable=fields[key], width=10).pack(side="left")

    # What is typed belongs to one attempt: cleared when it is saved or cancelled, so a
    # number never moves to the next attempt.
    typed_for = [None]

    def clear_label():
        result.set("valid")
        for field in fields.values():
            field.set("")

    def number(key):
        """The whole number typed, None when empty. Anything else goes on as typed: the
        visit refuses it, after it has judged the safety of what can be read."""
        text = fields[key].get().strip()
        return int(text) if text.isascii() and text.isdigit() else text or None

    def safety_procedure(why):
        stop_pace("safety stop")
        messagebox.showwarning(
            "DỪNG BUỔI ĐO", f"{why}\n\nBuổi đo đã dừng. Làm theo tài liệu an toàn mục 4, "
                            "6, 8: theo dõi người tham gia, gọi đầu mối y tế hoặc 115 nếu "
                            "có triệu chứng, ghi biên bản sự cố.")
        text = simpledialog.askstring("Biên bản", "Ghi lại diễn biến và xử trí:",
                                      parent=root)
        if text:
            core.act("stop_reason", reason=text)
        core.stop_recording("the visit was stopped")

    def tell(actions):
        """What a result decided, the stop first."""
        if "stop_visit" in actions:
            safety_procedure(vietnamese(visit.stops[-1]))
        if "skip_maneuvers" in actions:
            messagebox.showinfo(
                "An toàn", "Trung bình các lần đo M0 đã từ 140/90 mmHg trở lên: buổi này không "
                           "làm M1, M2 nữa, kể cả khi lần đo sau thấp hơn. Báo số đo cho người "
                           "tham gia và khuyên đi khám.")
        if "report_interarm" in actions:
            messagebox.showinfo("Hai tay chênh nhau", interarm_text(visit.interarm()))

    def save_label(said_yes=()):
        """``said_yes``: what the operator has confirmed of these values. The first
        question is about SBP and DBP alone: what they decide does not wait for the
        pulse."""
        try:
            actions = core.act(
                "label", result.get(), sbp=number("sbp"), dbp=number("dbp"),
                pulse=number("pulse"), note=fields["note"].get(), confirm=said_yes,
                deviation_reason=fields["deviation"].get().strip() or None)
        except NeedsConfirmation as exc:
            tell(exc.actions)
            if messagebox.askyesno("Xác nhận", confirm_text(exc)):
                save_label((*said_yes, *exc.fields, *exc.missing))
            return
        except VisitError as exc:      # the label waits, what it decided does not
            tell(exc.actions)
            raise
        clear_label()
        tell(actions)
    button("Lưu nhãn", save_label, attempt=False)

    section("Sửa và dừng")

    def with_reason(title, action):
        def run():
            text = simpledialog.askstring(title, "Lý do:", parent=root)
            if text:
                action(text)
        return run
    button("t0 nhầm", with_reason("t0 nhầm", lambda r: core.act("false_t0", reason=r)),
           attempt=False)

    def abort():
        text = simpledialog.askstring("Hủy lượt", "Lý do:", parent=root)
        if not text:
            return
        inflated = messagebox.askyesnocancel("Hủy lượt", "Cuff đã bơm trong lượt này?")
        if inflated is None:
            return
        core.act("abort", reason=text, inflated=inflated)
        clear_label()
    button("Hủy lượt (không nhãn)", abort, attempt=False)
    for name in ("M1", "M2"):
        button(f"Dừng nghiệm pháp {name}", with_reason(
            f"Dừng {name}", lambda r, n=name: (core.act("stop_maneuver", n, reason=r),
                                               stop_pace(f"{n} stopped"))), attempt=False)

    readjust_button = ttk.Button(second, text="Chỉnh lại LED một lần (buổi sau)",
                                 command=guarded(lambda: readjust()))

    def readjust():
        evidence = core.readjust or {}
        if evidence.get("decision") != "eligible":
            raise ValueError("chưa đủ điều kiện chỉnh lại LED")
        if not messagebox.askyesno("Chỉnh lại LED", f"Cửa sổ M0 đầu: {evidence.get('over')} "
                                   "chạm trần > 5 %. Chỉnh lại một lần (sai lệch protocol, "
                                   "led_readjusted=1 cho cả buổi)?"):
            return
        core.act("start_readjust", evidence=evidence)
        stop_recording_then(lambda: (start_recording(core, "cal", None), show_calibration()))
    if core.mode == "participant" and visit.session_number >= 2:
        readjust_button.pack(fill="x", pady=(4, 0))

    # -- recordings and the end -------------------------------------------------------
    waiting = {"then": None}

    def stop_recording_then(then):
        core.stop_recording("operator")
        waiting["then"] = then

    def new_recording():
        if core.mode != "participant":
            raise ValueError("Bản ghi mới chỉ có ở chế độ người tham gia")
        if core.link.alive():
            raise ValueError("Logger vẫn đang ghi: bản ghi mới chỉ mở sau khi nó dừng")
        if visit.open_attempt is not None:
            raise ValueError("Đóng lượt đang mở trước (lưu nhãn hoặc hủy lượt)")
        core.drain()
        if core.kind == "cal" or core.effective_lock is None:
            start_recording(core, "cal", None)
            show_calibration()
        else:
            start_recording(core, "meas", core.effective_lock)
        banner.pack_forget()
        warned[0] = False

    def finish():
        if core.mode != "participant":
            answer = messagebox.askyesnocancel(
                "Kết thúc", "Dừng ghi. Lưu lần chạy này?\n\nYes: lưu.\nNo: không lưu, xóa "
                            "thư mục của lần chạy thử này.\nCancel: quay lại.")
            if answer is None:
                return
            if answer is False:
                if messagebox.askyesno("Không lưu", f"Xóa hẳn thư mục\n{core.folder}?"):
                    core.discard()
                    root.destroy()
                return
            core.need_closed_attempts()
        else:
            core.need_closed_attempts()
            if not messagebox.askyesno("Kết thúc", "Dừng ghi và lưu buổi đo?"):
                return
        stop_pace("finish")
        stop_recording_then(done_recording)

    def done_recording():
        core.drain()
        text, n = core.write_outputs(core.link.stopped()[1])
        alive[0] = False
        messagebox.showinfo("Đã lưu", f"{text}\n{n} dòng nhật ký cuff\n{core.folder}")
        root.destroy()
        if on_finished is not None:
            on_finished(core)

    ttk.Button(second, text="Bản ghi mới (sau khi logger dừng)",
               command=guarded(new_recording)).pack(fill="x", pady=(10, 0))
    ttk.Button(second, text="Kết thúc ghi", command=guarded(finish)).pack(fill="x")
    root.protocol("WM_DELETE_WINDOW", guarded(finish))
    banner = tk.Label(right, text="", foreground="white", background="#b00020",
                      font=("Segoe UI", 12, "bold"))
    warned = [False]
    if core.kind == "cal":
        show_calibration()

    last_draw, last_scale = [0.0], [0.0]
    ecg_size = {"at": 0.0, "mv": None}
    alive = [True]
    axes[0].set_xlim(-10, 0)
    owner = (0, 1, 2, 3, 2)

    def refresh():
        if not alive[0]:
            return
        now = core.tick()
        if waiting["then"] is not None:
            done, _ = core.link.stopped()
            if done:
                core.drain()
                then, waiting["then"] = waiting["then"], None
                guarded(then)()
                if not alive[0]:
                    return
        if now - last_draw[0] >= 0.1:
            last_draw[0] = now
            traces = (core.live.trace(0xE1), core.live.trace(0xF1), core.live.trace(0xF2),
                      core.live.acc_magnitude(), core.live.trace(0xF3))
            for line, (x, y) in zip(lines, traces):
                line.set_data(*display_points(x, y))
            if now - last_scale[0] >= 1.0:
                last_scale[0] = now
                for n, ax in enumerate(axes):
                    data = [traces[i][1] for i, a in enumerate(owner) if a == n]
                    limits = y_limits(np.concatenate(data)) if data else None
                    if limits is not None:
                        ax.set_ylim(*limits)
            canvas.draw_idle()
        attempt = visit.open_attempt
        key = attempt.key if attempt else None
        if key != typed_for[0]:
            if typed_for[0] is not None:
                clear_label()
            typed_for[0] = key
        text = [f"{now / 60:5.1f} phút   lần bơm {visit.inflations()}/{visit.cap()}   "
                f"bản ghi {core.link.recording} ({core.kind})   gói mất "
                f"{sum(core.live.lost.values())}   LED {core.live.led}",
                "lượt mở: " + (f"{attempt.key} {attempt.phase}"
                               f"{' ' + ARMS[attempt.arm] if attempt.arm else ''}"
                               f"{' t0' if attempt.t0_s is not None else ''}"
                               f"{' cuff_end' if attempt.cuff_end_s is not None else ''}"
                               if attempt else "không")]
        arms = visit.screening_arms_left()
        if attempt is None and arms and not visit.stopped:
            text.append(f"SÀNG LỌC: lượt tới quấn cuff ở {ARMS[arms[0]].upper()}")
        silent = now - core.last_data_s
        if core.link.alive() and silent > SILENT_S:
            text.append(f"KHÔNG CÓ DỮ LIỆU MỚI từ {silent:.0f} s: kiểm tra cáp USB")
        rate, rate_warning = rate_text(core.live.rates(), core.config)
        text.extend(line for line in (rate, rate_warning) if line)
        if core.live.device_us is not None:
            text.append(checked_span_text(core.live.device_us, ingest))
        if core.tracker is not None:
            text.append("MÃ LED KHÓA: " + ("ĐÃ XÁC NHẬN" if visit.led_ready
                                           else "đang chờ xác nhận (0xD3 + 0xD2)"))
        problems = core.device_problems()
        if problems:
            text.append("THIẾT BỊ: " + "; ".join(problems))
        if core.live.status_seen:
            text.append(f"STATUS: {core.live.status_seen}")
        for kind, value in visit.reminders(now):
            text.append(f"NHẮC: {reminder_text(kind, value)}")
        if core.readjust and "decision" in core.readjust:
            text.append(f"Cửa sổ M0 đầu: {core.readjust['decision']} "
                        f"{core.readjust.get('over') or core.readjust.get('reason') or ''}")
        if visit.stopped:
            text.append(f"BUỔI ĐÃ DỪNG: {vietnamese(visit.stopped)}")
        text.extend(core.log_lines[-3:])
        status.set("\n".join(text))
        light = core.live.lights()
        lights.set(f"PPG bão hòa: {', '.join(light['saturated'])}"
                   if light["saturated"] else "")
        if now - ecg_size["at"] >= 1.0:
            ecg_size.update(at=now, mv=core.live.ecg_size_mv(ecg_signal, ecg_rule))
        line = ecg_light_text(light["lead_off"], ecg_size["mv"], ecg_rule["min_mv"])
        background, foreground = ecg_colors[bool(line)]
        ecg_line.configure(text=line, background=background, foreground=foreground)
        if pace["started"] is not None:
            elapsed = core.now() - pace["started"]
            at = breathing.phase_at(elapsed, core.config["breathing"])
            if at is None:
                stop_pace("end of 15 minutes")
                pace_text.set("")
            else:
                remind = (" — BẤM CUFF" if elapsed >= core.config["breathing"][
                    "remind_cuff_at_s"] else "")
                pace_text.set(f"{at[0].upper()} {at[1]:.0f} s   ({elapsed / 60:.1f} phút)"
                              f"{remind}")
        if core.calibration is not None:
            readings = core.live.dc()
            cal = core.calibration
            cal_text.set(
                f"Vòng {len(cal.rounds) + 1}/6   mã hiện tại {cal.codes}   chip báo "
                f"{core.live.led}\n" + "\n".join(
                    f"{c:5s} DC {w['mean_percent']:5.1f} %  trần {w['ceiling_samples']}  "
                    f"ALC {w['alc_packets']}  {w['seconds']:4.1f} s"
                    for c, w in readings.items()))
        state = "normal" if core.takes_commands() and not visit.stopped else "disabled"
        for b in attempt_buttons:
            b.configure(state=state)
        if core.readjust and core.readjust.get("decision") == "eligible" and \
                not visit.readjust_used:
            readjust_button.configure(state="normal")
        else:
            readjust_button.configure(state="disabled")
        if not core.link.alive() and not warned[0] and waiting["then"] is None:
            warned[0] = True
            banner.configure(text="LOGGER ĐÃ DỪNG: không còn dữ liệu mới. Đóng lượt đang mở, "
                                  "rồi bấm " + ("Kết thúc ghi." if visit.stopped
                                                else "Bản ghi mới hoặc Kết thúc ghi."))
            banner.pack(fill="x", before=canvas.get_tk_widget())
        root.after(50, refresh)

    refresh()


def build_prepare_screen(root, on_start):  # pragma: no cover - drawing only
    """Participant preparation: staff, visit, board, checklist, port."""
    import tkinter as tk
    from tkinter import messagebox, ttk

    config = load_config()
    part = config["participant"]
    root.title("Chuẩn bị buổi đo")
    outer = ttk.Frame(root, padding=12)
    outer.pack(fill="both", expand=True)
    canvas = tk.Canvas(outer)
    scroll = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
    frame = ttk.Frame(canvas)
    frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0, 0), window=frame, anchor="nw")
    canvas.configure(yscrollcommand=scroll.set)
    canvas.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    raw = raw_root(config)
    values = {}

    def combo(label, key, options, default=""):
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=label, width=28).pack(side="left")
        values[key] = tk.StringVar(value=default)
        ttk.Combobox(row, textvariable=values[key], values=options, width=40).pack(
            side="left")

    combo("Người vận hành (mã)", "operator", part["staff"])
    combo("Người theo dõi (mã)", "monitor", part["staff"])
    subjects = prep.subjects(raw)
    combo("Mã người tham gia", "subject", [prep.next_subject(raw), *subjects],
          prep.next_subject(raw))
    combo("Buổi", "session", list(prep.SESSIONS), "S001")
    combo("Mã bo", "board", part["boards"], (part["boards"] or [""])[0])
    builds = prep.firmware_builds(config, REPO)
    combo("Firmware nghiên cứu", "build", [f"{i}: {b.get('app_version')}"
                                          for i, b in enumerate(builds)], "0")
    combo("Nhiệt độ phòng (°C)", "room", [], "")
    ports = [d for d, _ in serial_ports()]
    combo("Cổng thiết bị", "port", ports, ports[0] if ports else "")
    m0_only = tk.BooleanVar(value=False)
    ttk.Checkbutton(frame, text="Chỉ đo M0", variable=m0_only).pack(anchor="w")
    # Pilot or not decides whether the person can enter the analysis: no default.
    pilot = tk.StringVar(value="")
    row = ttk.Frame(frame)
    row.pack(fill="x", pady=2)
    ttk.Label(row, text="Người này thuộc", width=28).pack(side="left")
    pilot_buttons = [ttk.Radiobutton(row, text=text, value=value, variable=pilot)
                     for text, value in (("Pilot", "1"), ("Thu chính", "0"))]
    for b in pilot_buttons:
        b.pack(side="left", padx=4)
    person = ttk.LabelFrame(frame, text="Theo phiếu sàng lọc (chỉ buổi 1)", padding=6)
    person.pack(anchor="w", pady=4)
    typed = {name: tk.StringVar() for name in ("age", "sex", "hand", "arm", "cuff")}
    for n, (text, name, choices) in enumerate((
            ("Tuổi", "age", None), ("Giới tính", "sex", tuple(SEX_LABELS)),
            ("Tay thuận", "hand", tuple(HAND_LABELS)),
            ("Chu vi bắp tay phải (cm)", "arm", None), ("Cỡ vòng bít", "cuff", None))):
        ttk.Label(person, text=text).grid(row=0, column=n, padx=4, sticky="w")
        if choices:
            ttk.Combobox(person, textvariable=typed[name], values=choices, width=10,
                         state="readonly").grid(row=1, column=n, padx=4)
        else:
            ttk.Entry(person, textvariable=typed[name], width=14).grid(row=1, column=n,
                                                                       padx=4)
    info = tk.StringVar()
    ttk.Label(frame, textvariable=info, foreground="#a33", wraplength=900).pack(anchor="w")
    problem = prep.approval_problem(config)
    if problem:
        ttk.Label(frame, text=f"Mục 1 của danh sách kiểm tra chưa đánh Đạt được: {problem}.",
                  foreground="#a33", wraplength=900).pack(anchor="w")
    ttk.Label(frame, text=f"Giờ máy: {datetime.now().astimezone().isoformat()}  "
                          "(so với đồng hồ chuẩn)").pack(anchor="w", pady=(6, 0))
    ttk.Label(frame, text="Danh sách kiểm tra (mỗi mục: Đạt, hoặc Không áp dụng + lý do)",
              font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(10, 2))
    answers = []
    for text in prep.checklist(config):
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=2)
        choice, why = tk.StringVar(value=""), tk.StringVar()
        ttk.Combobox(row, textvariable=choice, values=("Đạt", "Không áp dụng"), width=14,
                     state="readonly").pack(side="left")
        ttk.Entry(row, textvariable=why, width=24).pack(side="left", padx=4)
        ttk.Label(row, text=text, wraplength=700, justify="left").pack(side="left")
        answers.append((choice, why))

    def describe(*_):
        subject, session = values["subject"].get(), values["session"].get()
        later = session == "S002"
        for b in pilot_buttons:
            b.configure(state="disabled" if later else "normal")
        pilot.set("")
        for child in person.winfo_children():
            if not isinstance(child, ttk.Label):
                child.configure(state="disabled" if later else (
                    "readonly" if isinstance(child, ttk.Combobox) else "normal"))
        try:
            if later:
                first = prep.session1_facts(raw, subject) or {}
                pilot.set({True: "1", False: "0"}.get(first.get("pilot"), ""))
                gap = prep.gap_days(raw, subject)
                lock, path, _ = prep.session1_lock(raw, subject)
                size = (first.get("participant") or {}).get("cuff_size", "chưa ghi")
                info.set(f"Buổi 2: cách buổi 1 {gap} ngày (7–28 ngày theo protocol). Cỡ vòng "
                         f"bít buổi 1: {size}. Mã LED khóa từ {path.parent.name}: {lock}")
            elif prep.visit_info(raw, subject, session):
                info.set("Buổi này đã có: chỉ mở được ở chế độ khôi phục.")
            else:
                info.set("")
        except (prep.PrepError, OSError, ValueError, TypeError) as exc:
            info.set(str(exc))
    values["subject"].trace_add("write", describe)
    values["session"].trace_add("write", describe)
    describe()

    def start():
        ticks = []
        for choice, why in answers:
            if choice.get() == "Đạt":
                ticks.append("met")
            elif choice.get() == "Không áp dụng":
                ticks.append(("not_applicable", why.get()))
            else:
                ticks.append(None)
        try:
            on_start({
                "operator": values["operator"].get(), "monitor": values["monitor"].get(),
                "subject": values["subject"].get().strip().upper(),
                "session": values["session"].get(), "board": values["board"].get(),
                "build": values["build"].get().split(":")[0] or "0",
                "room_temp_c": prep.decimal(values["room"].get(), "nhiệt độ phòng"),
                "answers": ticks, "port": values["port"].get(), "m0_only": m0_only.get(),
                "pilot": {"1": True, "0": False}.get(pilot.get()),
                "participant": participant_fields({k: v.get() for k, v in typed.items()})})
        except (ValueError, OSError, prep.PrepError) as exc:
            messagebox.showwarning("Chưa bắt đầu được", str(exc))
            return
        outer.destroy()
    ttk.Button(frame, text="Bắt đầu buổi đo", command=start).pack(anchor="w", pady=10,
                                                                   ipadx=20, ipady=6)


CORRECTION_LABELS = {
    "status": "Kết quả (valid, no_result, device_error)", "sbp_mmhg": "SBP (mmHg)",
    "dbp_mmhg": "DBP (mmHg)", "pulse_rate_bpm": "Mạch (lần/phút)", "note": "Ghi chú",
    "device_session_id": "SESSION_ID của MCU", "t0_event_ordinal": "Số thứ tự sự kiện t0",
    "cuff_end_event_ordinal": "Số thứ tự sự kiện cuff xả xong",
    "phase_mark_event_ordinal": "Số thứ tự mốc pha", "pilot": "Pilot (1) hay thu chính (0)",
    "led_readjusted": "Đã chỉnh lại LED (0 hoặc 1)", "participant.age_years": "Tuổi",
    "participant.sex": "Giới tính (male, female)",
    "participant.handedness": "Tay thuận (right, left, both)",
    "participant.arm_circumference_cm": "Chu vi bắp tay phải (cm)",
    "participant.cuff_size": "Cỡ vòng bít"}
WHOLE_VISIT = "Cả buổi"


def correction_values(visit_dir):
    """What the correction window offers: {attempt or ``WHOLE_VISIT``: {column: text
    as it stands}}."""
    from software.session_app import after

    rows, facts = after.read_rows(Path(visit_dir) / after.CUFF_LOG), after.visit_facts(visit_dir)
    out = {f"{r['event_id']} {r['phase']}": {c: r[c] for c in after.ROW_COLUMNS} for r in rows}
    whole = {"pilot": {True: "1", False: "0"}.get(facts["pilot"], "")}
    if rows:
        whole["led_readjusted"] = rows[0]["led_readjusted"]
    whole.update({f"{after.PARTICIPANT}{k}": str(v)
                  for k, v in (facts["participant"] or {}).items()})
    return {**out, WHOLE_VISIT: whole}


def build_correction_window(top, visit_dir, config, on_done):
    """Change values of one attempt, or of the whole visit, with a reason and a code
    (spec 10.3); the changed fields alone are recorded."""
    import tkinter as tk
    from tkinter import messagebox, ttk

    from software.session_app import after

    values = correction_values(visit_dir)
    top.title("Sửa nhật ký cuff")
    frame = ttk.Frame(top, padding=12)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, wraplength=520, justify="left", text=(
        "Chọn lượt cần sửa rồi gõ giá trị đúng theo phiếu giấy. Một người thứ hai phải đối "
        "chiếu với phiếu. Giá trị cũ, giá trị mới, lý do và mã hai người đều được ghi vào "
        "nhật ký buổi. Sửa xong phải chạy lại bước 3 và 4.")).pack(anchor="w", pady=(0, 8))
    choice = tk.StringVar(value=next(iter(values)))
    box = ttk.Combobox(frame, textvariable=choice, values=tuple(values), state="readonly")
    box.pack(anchor="w")
    grid = ttk.Frame(frame)
    grid.pack(fill="x", pady=8)
    fields = {}

    def show(*_):
        for child in grid.winfo_children():
            child.destroy()
        fields.clear()
        for n, (column, text) in enumerate(values[choice.get()].items()):
            ttk.Label(grid, text=CORRECTION_LABELS[column]).grid(row=n, column=0, sticky="w")
            fields[column] = tk.StringVar(value=text)
            ttk.Entry(grid, textvariable=fields[column], width=30).grid(row=n, column=1)
    choice.trace_add("write", show)
    show()
    reason, by, checked_by = tk.StringVar(), tk.StringVar(), tk.StringVar()
    for text, variable in (("Lý do", reason), ("Mã người sửa", by),
                           ("Mã người đối chiếu phiếu", checked_by)):
        row = ttk.Frame(frame)
        row.pack(fill="x")
        ttk.Label(row, text=text, width=26).pack(side="left")
        if variable is reason:
            ttk.Entry(row, textvariable=variable, width=50).pack(side="left")
        else:
            ttk.Combobox(row, textvariable=variable, width=16,
                         values=tuple(config["participant"]["staff"])).pack(side="left")

    def save():
        event = choice.get().split()[0] if choice.get() != WHOLE_VISIT else "*"
        changes = [{"event_id": event, "column": c, "new": v.get().strip()}
                   for c, v in fields.items() if v.get().strip() != values[choice.get()][c]]
        if not changes:
            messagebox.showinfo("Không có gì đổi", "Chưa sửa giá trị nào.", parent=top)
            return
        try:
            after.correct_cuff_log(visit_dir, reason.get(), by.get(), checked_by.get(),
                                   changes, config)
        except (ValueError, OSError) as exc:
            messagebox.showwarning("Chưa sửa được", vietnamese(str(exc)), parent=top)
            return
        top.destroy()
        on_done(f"Đã sửa {len(changes)} giá trị và khóa lại. Chạy lại bước 3 và 4.")
    save_button = ttk.Button(frame, text="Lưu và khóa lại", command=save)
    save_button.pack(anchor="w", pady=(8, 0))
    return {"choice": choice, "fields": fields, "reason": reason, "by": by,
            "checked_by": checked_by, "save": save_button}


def build_after_screen(root, visit_dir, config=None):  # pragma: no cover - drawing only
    """Finalize a visit: check, lock, ingest and report, backup; and what comes before
    when something went wrong (spec 10.3)."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk

    from software.session_app import after

    config = config or load_config()
    interim = interim_root(config)
    device_config = REPO / prep.INGEST_CONFIG
    root.title(f"Sau buổi đo {Path(visit_dir).parent.name} {Path(visit_dir).name}")
    frame = ttk.Frame(root, padding=16)
    frame.pack(fill="both", expand=True)
    state = tk.StringVar()
    log = tk.Text(frame, height=22, width=110)
    ttk.Label(frame, textvariable=state, font=("Segoe UI", 11), justify="left").pack(
        anchor="w")
    busy = {"thread": None}

    def show(text):
        log.insert("end", text + "\n")
        log.see("end")

    def refresh_state():
        s = after.status(visit_dir, interim)
        yes = {True: "có", False: "chưa"}
        lost = [n for n, p in s["recordings"].items() if p == after.INTERRUPTED]
        lines = ["Bản ghi: " + ", ".join(
            f"{n} ({'đủ' if p is None else 'không có manifest' if n in lost else p})"
            for n, p in s["recordings"].items()),
            f"Nhật ký cuff đã khóa: {yes[s['cuff_log_locked']]}   Ingest và chỉ mục khớp nhật "
            f"ký: {yes[s['indexed']]}   Sao lưu đã kiểm: {yes[s['backed_up']]}   Số giá trị đã "
            f"sửa: {s['corrections']}",
            f"BUỔI ĐÃ ĐÓNG: {yes[s['closed']].upper()}"]
        if not s["cuff_log"]:
            lines.append("Chưa có cuff_log.csv (ứng dụng tắt giữa buổi): bấm Dựng lại nhật ký "
                         "cuff.")
        if s["changed_outside"]:
            lines.append("cuff_log.csv khác với bản trong nhật ký buổi: file hỏng thì bấm Dựng "
                         "lại nhật ký cuff.")
        undeclared = [n for n in lost if n not in s["interrupted"]]
        if undeclared:
            lines.append(f"{', '.join(undeclared)} không có manifest: nếu logger đã tắt hẳn, "
                         "bấm Khai bản ghi bị ngắt.")
        state.set("\n".join(lines))

    def run(label, work):
        if busy["thread"] is not None and busy["thread"].is_alive():
            messagebox.showinfo("Đang chạy", "Chờ bước trước xong.")
            return
        result = {}

        def body():
            try:
                result["ok"] = work()
            except (ValueError, OSError) as exc:
                result["error"] = vietnamese(str(exc))
            except Exception as exc:  # noqa: BLE001 - shown to the operator
                result["error"] = f"{type(exc).__name__}: {exc}"
        show(f"--- {label} ---")
        busy["thread"] = threading.Thread(target=body, daemon=True)
        busy["thread"].start()

        def poll():
            if busy["thread"].is_alive():
                root.after(300, poll)
                return
            show(json.dumps(result, ensure_ascii=False, indent=1, default=str)[:4000])
            refresh_state()
        poll()

    def check():
        return {"recordings": after.verify(visit_dir),
                "cuff_log": [vietnamese(p) for p in after.reconcile(
                    visit_dir, after.read_rows(Path(visit_dir) / after.CUFF_LOG))]}

    def ingest():
        outs = after.ingest(visit_dir, interim, device_config)
        index = after.index(visit_dir, outs)
        folder = after.report(visit_dir, interim, outs)
        return {"ingest": [str(o) for o in outs], "cuffs": len(index["event_ids"]),
                "report": str(folder)}

    def backup():
        target = filedialog.askdirectory(title="Ổ sao lưu (đã mã hóa)", parent=root)
        if not target:
            return
        run("Sao lưu", lambda: after.backup(visit_dir, interim, target)["verified"])

    def signed(title, question):
        """(reason, code) typed by the operator, or None."""
        reason = simpledialog.askstring(title, question, parent=root)
        if not reason:
            return None
        by = simpledialog.askstring(title, "Mã của bạn (trong danh sách người trực):",
                                    parent=root)
        return (reason, by) if by else None

    def interrupted():
        declared = after.interrupted(visit_dir)
        names = [n for n in after.without_manifest(visit_dir) if n not in declared]
        if not names:
            messagebox.showinfo("Bản ghi bị ngắt", "Không có bản ghi nào cần khai.",
                                parent=root)
            return
        answer = signed("Bản ghi bị ngắt", f"{', '.join(names)} không có manifest. Khai rồi "
                        "thì nhãn của nó vẫn giữ, tín hiệu của nó không dùng.\n\nVì sao bản "
                        "ghi bị ngắt?")
        if answer:
            run("Khai bản ghi bị ngắt", lambda: [after.declare_interrupted(
                visit_dir, n, *answer)["recording"] for n in names])

    def rebuild():
        left = None if after.journaled_text(visit_dir) else after.left_open(visit_dir, config)
        paper = by = None
        if left is not None:
            text = simpledialog.askstring(
                "Dựng lại nhật ký cuff", f"Lượt {left.key} ({left.phase}) còn mở khi ứng dụng "
                "tắt. Phiếu giấy ghi gì?\n\nGõ 120/80 66 (tâm thu/tâm trương mạch), no_result "
                "hoặc device_error. Để trống nếu phiếu không ghi kết quả.", parent=root)
            if text is None:
                return
            if text.strip():
                paper = after.paper_answer(text)
            else:
                pumped = messagebox.askyesnocancel(
                    "Dựng lại nhật ký cuff", "Cuff đã bơm ở lượt đó chưa?", parent=root)
                if pumped is None:
                    return
                paper = {"abort": "ứng dụng tắt giữa lượt, phiếu không ghi kết quả",
                         "inflated": pumped}
            by = simpledialog.askstring("Dựng lại nhật ký cuff", "Mã người đọc phiếu giấy:",
                                        parent=root)
        run("Dựng lại nhật ký cuff", lambda: after.rebuild(visit_dir, config, paper, by)[
            "cuff_rows"])

    def correct():
        def done(text):
            show(text)
            refresh_state()
        build_correction_window(tk.Toplevel(root), visit_dir, config, done)

    def asked(action):
        def go():
            try:
                action()
            except (ValueError, OSError) as exc:
                messagebox.showwarning("Không làm được", vietnamese(str(exc)), parent=root)
        return go

    row = ttk.LabelFrame(frame, text="Khi có sự cố hoặc cần sửa", padding=4)
    row.pack(anchor="w", pady=(8, 0))
    for text, action in (("Khai bản ghi bị ngắt…", interrupted),
                         ("Dựng lại nhật ký cuff…", rebuild),
                         ("Sửa nhật ký cuff…", correct)):
        ttk.Button(row, text=text, command=asked(action)).pack(side="left", padx=4)
    row = ttk.Frame(frame)
    row.pack(anchor="w", pady=8)
    for text, action in (("1. Kiểm tra", lambda: run("Kiểm tra", check)),
                         ("2. Khóa nhật ký cuff",
                          lambda: run("Khóa", lambda: after.lock_cuff_log(visit_dir))),
                         ("3. Ingest + index + báo cáo", lambda: run("Ingest", ingest)),
                         ("4. Sao lưu", backup)):
        ttk.Button(row, text=text, command=action).pack(side="left", padx=4)
    log.pack(fill="both", expand=True)
    refresh_state()


def build_sessions_window(root):  # pragma: no cover - drawing only
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    from software.session_app import sessions

    config = load_config()
    window = tk.Toplevel(root)
    window.title("Danh sách buổi đo")
    columns = ("subject_id", "session_id", "pilot", "created_utc", "recordings", "inflations",
               "valid", "no_result", "device_error", "stopped", "led_readjusted", "indexed",
               "backed_up", "gap_days")
    tree = ttk.Treeview(window, columns=columns, show="headings", height=20)
    for c in columns:
        tree.heading(c, text=c)
        tree.column(c, width=90)
    tree.pack(fill="both", expand=True)

    def fill():
        tree.delete(*tree.get_children())
        for row in sessions.list_visits(raw_root(config)):
            tree.insert("", "end", values=[row.get(c) if not isinstance(row.get(c), list)
                                           else ",".join(row[c]) for c in columns])

    def do_import():
        folder = filedialog.askdirectory(title="Thư mục sao lưu của buổi", parent=window)
        if not folder:
            return
        try:
            dest = sessions.import_visit(folder, raw_root(config), interim_root(config))
        except (sessions.ImportErrorVisit, OSError, ValueError) as exc:
            messagebox.showwarning("Không nhập được", str(exc), parent=window)
            return
        messagebox.showinfo("Đã nhập", str(dest), parent=window)
        fill()

    def finalize():
        selected = tree.selection()
        if not selected:
            return
        subject, session = tree.item(selected[0])["values"][:2]
        visit = raw_root(config) / subject / session
        asked = recover(visit)
        writing = still_writing(visit)
        if writing:
            messagebox.showwarning(
                "Logger còn ghi", f"Bản ghi {writing} vẫn đang lớn lên. Đã yêu cầu dừng "
                "({asked}); chờ logger dừng rồi mở lại.".format(asked=asked), parent=window)
            return
        top = tk.Toplevel(root)
        build_after_screen(top, visit, config)

    row = ttk.Frame(window)
    row.pack(fill="x")
    ttk.Button(row, text="Nhập buổi đo", command=do_import).pack(side="left", padx=4)
    ttk.Button(row, text="Mở phần Sau buổi / khôi phục", command=finalize).pack(
        side="left", padx=4)
    ttk.Button(row, text="Làm mới", command=fill).pack(side="left", padx=4)
    fill()


def still_writing(visit_dir, wait_s=3.0):
    """Recordings without a manifest whose raw.bin grows over ``wait_s``."""
    def sizes():
        return {rec.name: (rec / "raw.bin").stat().st_size
                for rec in Path(visit_dir).iterdir()
                if rec.is_dir() and RECORDING.fullmatch(rec.name)
                and (rec / "raw.bin").exists()
                and not (rec / "session_manifest.json").exists()}
    before = sizes()
    if not before:
        return []
    time.sleep(wait_s)
    after = sizes()
    return sorted(name for name, size in after.items() if size != before.get(name))


def recover(visit_dir):
    """An existing visit after an app crash: ask any logger still writing one of
    its recordings to stop (its stop file), keep every file; acquisition does not
    restart for that visit (decided 2026-11-29)."""
    asked = []
    for rec in sorted(Path(visit_dir).iterdir()):
        if rec.is_dir() and RECORDING.fullmatch(rec.name) and \
                not (rec / "session_manifest.json").exists():
            stop = Path(visit_dir) / f"stop_{rec.name}"
            if not stop.exists():
                stop.write_text("stop (recovery)\n", encoding="utf-8")
                asked.append(rec.name)
    return asked


def build_start_screen(root, on_start, on_participant=None):  # pragma: no cover
    """The first screen: mode, serial port, metadata, session; participant mode
    when the config allows it; session list."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    settings = load_settings()
    config = load_config()
    missing = prep.participant_missing(config, REPO)
    root.title("Ứng dụng buổi đo")
    frame = ttk.Frame(root, padding=20)
    frame.pack(fill="both", expand=True)
    big = ("Segoe UI", 12)
    ttk.Label(frame, text="Ứng dụng buổi đo", font=("Segoe UI", 18, "bold")).pack(
        anchor="w", pady=(0, 12))
    ttk.Label(frame, text="Chế độ", font=big).pack(anchor="w")
    mode = tk.StringVar(value=settings.get("mode", "demo"))
    ttk.Radiobutton(frame, text="Demo: dữ liệu giả lập, không cần thiết bị", value="demo",
                    variable=mode).pack(anchor="w")
    ttk.Radiobutton(frame, text="Bring-up: thiết bị thật trên bàn, chưa có người tham gia",
                    value="bringup", variable=mode).pack(anchor="w")
    ttk.Radiobutton(frame, text="Người tham gia" + ("" if not missing else " (chưa mở được)"),
                    value="participant", variable=mode,
                    state="normal" if not missing else "disabled").pack(anchor="w")
    if missing:
        ttk.Label(frame, foreground="#666", wraplength=640, justify="left",
                  text="Chế độ người tham gia mở khi đủ: " + "; ".join(missing) + ".").pack(
            anchor="w", pady=(0, 10))
    ttk.Label(frame, text="Cổng thiết bị (bring-up)", font=big).pack(anchor="w")
    row = ttk.Frame(frame)
    row.pack(fill="x")
    port = tk.StringVar()
    ports = ttk.Combobox(row, textvariable=port, width=50, state="readonly")
    ports.pack(side="left")
    found = tk.StringVar()

    def rescan():
        items = [f"{device} — {description}" for device, description in serial_ports()]
        ports["values"] = items
        last = settings.get("port")
        chosen = next((i for i in items if last and i.startswith(last + " ")), None)
        port.set(chosen or (items[0] if items else ""))
        found.set(f"Tìm thấy {len(items)} cổng." if items else
                  "Chưa thấy cổng nào: kiểm tra cáp USB có truyền dữ liệu, rồi bấm Dò lại.")
    ttk.Button(row, text="Dò lại", command=rescan).pack(side="left", padx=6)
    ttk.Label(frame, textvariable=found, foreground="#a33", wraplength=640).pack(
        anchor="w", pady=(0, 10))
    rescan()
    ttk.Label(frame, text="File metadata của bản ghi (bring-up)", font=big).pack(anchor="w")
    row = ttk.Frame(frame)
    row.pack(fill="x", pady=(0, 10))
    metadata = tk.StringVar(value=settings.get("metadata", ""))
    ttk.Entry(row, textvariable=metadata, width=60).pack(side="left")

    def browse():
        path = filedialog.askopenfilename(title="Chọn metadata", parent=root,
                                          filetypes=[("JSON", "*.json")])
        if path:
            metadata.set(path)
    ttk.Button(row, text="Chọn…", command=browse).pack(side="left", padx=6)
    ttk.Label(frame, text="Buổi (demo, bring-up)", font=big).pack(anchor="w")
    row = ttk.Frame(frame)
    row.pack(fill="x", pady=(0, 16))
    session = tk.StringVar(value="S001")
    for value, text in (("S001", "Buổi 1"), ("S002", "Buổi 2")):
        ttk.Radiobutton(row, text=text, value=value, variable=session).pack(side="left")
    m0_only = tk.BooleanVar(value=False)
    ttk.Checkbutton(row, text="Chỉ đo M0", variable=m0_only).pack(side="left", padx=20)

    def start():
        if mode.get() == "participant":
            frame.destroy()
            if on_participant is not None:
                on_participant()
            return
        options = {"mode": mode.get(), "session": session.get(), "m0_only": m0_only.get()}
        if options["mode"] == "bringup":
            if not port.get():
                messagebox.showwarning("Thiếu cổng", found.get() or "Chọn cổng thiết bị.")
                return
            options["port"] = port.get().split(" — ")[0]
            options["metadata"] = metadata.get().strip()
        save_settings({"mode": options["mode"], "port": options.get("port"),
                       "metadata": options.get("metadata", metadata.get())})
        try:
            on_start(options)
        except (ValueError, OSError) as exc:
            messagebox.showwarning("Chưa bắt đầu được", str(exc))
            return
        frame.destroy()
    row = ttk.Frame(frame)
    row.pack(anchor="w")
    ttk.Button(row, text="Bắt đầu", command=start).pack(side="left", ipadx=20, ipady=6)
    ttk.Button(row, text="Danh sách buổi / nhập / sau buổi",
               command=lambda: build_sessions_window(root)).pack(side="left", padx=10)
    return frame


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--demo", action="store_true", help="SYNTHETIC device")
    parser.add_argument("--demo-minutes", type=float, default=15.0)
    parser.add_argument("--port", help="Serial port of the device (bring-up)")
    parser.add_argument("--metadata", type=Path, help="Bring-up session metadata")
    parser.add_argument("--session", default="S001", choices=("S001", "S002"))
    parser.add_argument("--m0-only", action="store_true")
    parser.add_argument("--output", type=Path, help="New folder (default runs/session_app/)")
    args = parser.parse_args()
    if args.demo and args.port:
        parser.error("choose --demo or --port")
    import tkinter as tk

    root = tk.Tk()

    def after_visit(core):
        if core.mode == "participant":
            top = tk.Tk()
            build_after_screen(top, core.folder, core.config)

    def participant():
        build_prepare_screen(root, lambda options: build_window(
            start_participant(options), root, after_visit))

    if not args.demo and not args.port:
        build_start_screen(root, lambda options: build_window(start_session(**options), root),
                           participant)
    else:
        if args.port and args.metadata is None:
            parser.error("--port needs --metadata")
        core = start_session("demo" if args.demo else "bringup", args.session,
                             args.m0_only, args.port, args.metadata, args.demo_minutes,
                             args.output)
        build_window(core, root)
    root.mainloop()


if __name__ == "__main__":
    main()
