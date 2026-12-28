"""Preparation of a study session in the session app (spec section 5, decided
2026-11-27; participant gate and device check decided 2026-11-29).

Pure code apart from small reads and exclusive creates of files under the raw
root, which the functions name. Nothing here writes a recording.

- Participant mode opens only when the versioned app config holds every value
  of ``participant`` and the research firmware list has at least one build.
- A visit folder ``<raw>/SUB###/S00n/`` is created exclusively; an existing one
  opens only in recovery (spec 6.6, decided 2026-11-29: no new acquisition).
- ``visit.json`` also says whether the subject is a pilot subject (a choice of the
  operator without a default, the same in both sessions) and, in session 1, holds
  the participant fields of the screening form (decided 2026-12-23).
- The measurement metadata of session 1 holds the subject's LED lock; session 2
  takes it from there with that file's SHA-256 (protocol 6.1).
- Before measuring, the current MCU's 0xD1 must match a research build and the
  running MAX30101 0xD2 the study ADC range.
"""

import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from software.data_io.packet_receiver import validate_metadata
from software.device.session_index import RECORDING

SUBJECT = re.compile(r"SUB[0-9]{3}")
SESSIONS = ("S001", "S002")
VISIT_FILE = "visit.json"
VISIT_VERSION = "session-app-visit-v2"
CONFIG_VERSION = "session-app-v2"      # the config participant mode runs with
# As ``session2_window_days`` and ``site_utc_offset`` of the RQ1 analysis config
# (SAP v1 section 2): whole calendar days at the site.
GAP_DAYS = (7, 28)
# The two files that hold the latency L: the metadata every recording copies, and
# the ingest config with the setup L was measured on (Packet Schema V0.2 section 7).
TEMPLATE = "configs/session_app/session_metadata_template_v1.json"
INGEST_CONFIG = "configs/data/device_session_v2.json"
SITE = timezone(timedelta(hours=7))
SEXES = ("male", "female")
HANDS = ("right", "left", "both")
class PrepError(ValueError):
    """A preparation step the rules refuse."""


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# -- participant gate -------------------------------------------------------------
def firmware_builds(config, repo):
    path = Path(repo) / config["participant"]["research_firmware"]
    if not path.is_file():
        return []
    return list(load_json(path).get("builds") or [])


def latency_missing(config, repo):
    """Why the recordings of a visit made now would get no PAT (operator wording,
    spec 10.3): L cannot be added after a recording, whose metadata are hashed."""
    channels = load_json(Path(repo) / TEMPLATE)["channels"]
    setup = load_json(Path(repo) / INGEST_CONFIG)["latency_setup"]
    out = []
    for key, name in (("0xE1", "ECG"), ("0xF1", "PPG xanh")):
        value = channels[key]["latency_l_us"]
        if value is None:
            out.append(f"độ trễ L của {name} (mẫu metadata, {key})")
        elif value != setup["latency_l_us"][key]:
            out.append(f"độ trễ L của {name} giống nhau ở mẫu metadata và latency_setup")
    boards = [b for b in config["participant"].get("boards") or [] if str(b).strip()]
    other = [b for b in boards if b not in setup["boards"]]
    if other:
        out.append(f"mã bo đã đo độ trễ (latency_setup.boards chưa có {', '.join(other)})")
    return out


def participant_missing(config, repo):
    """What still keeps participant mode closed (operator wording); empty when it
    may open."""
    if config.get("version") != CONFIG_VERSION:
        return [f"config ứng dụng bản {CONFIG_VERSION}"]
    p, out = config["participant"], []
    if not str(p.get("approved_protocol_version") or "").strip():
        out.append("phiên bản đề cương nhóm dùng (approved_protocol_version)")
    staff = [s for s in p.get("staff") or [] if str(s).strip()]
    if len(set(staff)) < 2:
        out.append("ít nhất hai mã người trực (staff)")
    if not str(p.get("cuff_device_model") or "").strip():
        out.append("model máy đo huyết áp (cuff_device_model)")
    if p.get("spo2_adc_rge") not in (0, 1, 2, 3):
        out.append("dải ADC đã chọn (spo2_adc_rge, giá trị thanh ghi 0-3)")
    if not [b for b in p.get("boards") or [] if str(b).strip()]:
        out.append("mã bo (boards)")
    if not firmware_builds(config, repo):
        out.append("firmware nghiên cứu đã đóng băng (configs/hardware/research_firmware.json)")
    return out + latency_missing(config, repo)


def staff_ok(config, operator, monitor):
    staff = set(config["participant"]["staff"])
    if operator not in staff or monitor not in staff:
        raise PrepError("người vận hành và người theo dõi phải có trong danh sách người trực")
    if operator == monitor:
        raise PrepError("người vận hành và người theo dõi phải là hai người khác nhau")


# -- visits on disk -----------------------------------------------------------------
def subjects(raw_root):
    root = Path(raw_root)
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and SUBJECT.fullmatch(p.name))


def next_subject(raw_root):
    used = [int(s[3:]) for s in subjects(raw_root)]
    return f"SUB{(max(used) + 1 if used else 1):03d}"


def visit_dir(raw_root, subject, session):
    if not SUBJECT.fullmatch(subject or ""):
        raise PrepError("mã người tham gia phải là SUB và 3 chữ số")
    if session not in SESSIONS:
        raise PrepError("mỗi người đúng 2 buổi: S001 hoặc S002 (protocol mục 3)")
    return Path(raw_root) / subject / session


def visit_info(raw_root, subject, session):
    path = visit_dir(raw_root, subject, session) / VISIT_FILE
    return load_json(path) if path.is_file() else None


def calendar_days(first, second):
    """Calendar days at the site between two times with a UTC offset, as the
    analysis counts them (SAP v1 section 2): 23:30 to 00:30 is one day."""
    return (second.astimezone(SITE).date() - first.astimezone(SITE).date()).days


def gap_days(raw_root, subject, now=None):
    """Calendar days since session 1 was created, or None when there is none."""
    first = visit_info(raw_root, subject, "S001")
    if not first:
        return None
    return calendar_days(datetime.fromisoformat(first["created_utc"]),
                         now or datetime.now(timezone.utc))


def session1_facts(raw_root, subject):
    """What session 1 says of the person, after corrections (``after.visit_facts``); None
    without a session 1."""
    if visit_info(raw_root, subject, "S001") is None:
        return None
    from software.session_app.after import visit_facts

    return visit_facts(visit_dir(raw_root, subject, "S001"))


def pilot_choice(raw_root, subject, session, pilot):
    """The operator's answer to "is this a pilot subject?": True or False, never
    left open; session 2 keeps the answer of session 1 (SAP v1 section 2: a pilot
    subject stays out of the analysis with every session)."""
    if session != "S001":
        first = session1_facts(raw_root, subject)
        if first is None:
            raise PrepError(f"{subject} chưa có buổi 1")
        name = {True: "pilot", False: "thu chính"}.get(first["pilot"], "chưa rõ")
        if first["pilot"] is not pilot:
            raise PrepError(f"{subject} ở buổi 1 ghi là {name}: buổi 2 phải giống buổi 1")
    if not isinstance(pilot, bool):
        raise PrepError("phải chọn người này thuộc pilot hay thu chính")
    return pilot


def decimal(text, what):
    """A typed number, decimal comma or point; None when the field is empty."""
    text = str(text).strip().replace(",", ".")
    try:
        return float(text) if text else None
    except ValueError:
        raise PrepError(f"{what} phải là một số") from None


def whole(value):
    """A float without a fraction as int (an age typed as text); others unchanged."""
    return int(value) if value is not None and value == int(value) else value


def participant_record(config, values):
    """The participant fields of session 1 (screening form sections 3 and 5): age in
    whole years, sex, writing hand, right upper-arm circumference in cm and cuff
    size. No name and no date of birth."""
    limits = config["participant"]["fields"]
    age, arm = values.get("age_years"), values.get("arm_circumference_cm")
    low, high = limits["age_years"]
    if not isinstance(age, int) or isinstance(age, bool) or not low <= age <= high:
        raise PrepError(f"tuổi phải là số nguyên từ {low} đến {high} (protocol mục 4.2)")
    if values.get("sex") not in SEXES:
        raise PrepError("chọn giới tính theo phiếu sàng lọc")
    if values.get("handedness") not in HANDS:
        raise PrepError("chọn tay thuận theo phiếu sàng lọc")
    low, high = limits["arm_circumference_cm"]
    if not isinstance(arm, (int, float)) or isinstance(arm, bool) or not low <= arm <= high:
        raise PrepError(f"chu vi bắp tay phải tính bằng cm, từ {low} đến {high}")
    size = str(values.get("cuff_size") or "").strip()
    if not size:
        raise PrepError("ghi cỡ vòng bít đang dùng")
    return {"age_years": age, "sex": values["sex"], "handedness": values["handedness"],
            "arm_circumference_cm": float(arm), "cuff_size": size}


def allocate(raw_root, subject, session, info, now=None):
    """Create ``<raw>/SUB/S`` and its ``visit.json`` exclusively; refuse an
    existing visit (it opens in recovery) and session 2 without session 1."""
    folder = visit_dir(raw_root, subject, session)
    if session == "S002" and visit_info(raw_root, subject, "S001") is None:
        raise PrepError(f"{subject} chưa có buổi 1")
    folder.parent.mkdir(parents=True, exist_ok=True)
    try:
        folder.mkdir()
    except FileExistsError:
        raise PrepError(f"{subject} {session} đã có: chỉ mở được ở chế độ khôi phục") from None
    record = {"version": VISIT_VERSION, "subject_id": subject, "session_id": session,
              "created_utc": (now or datetime.now(timezone.utc)).isoformat(), **info}
    with open(folder / VISIT_FILE, "x", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    return folder


def next_recording(folder, kind):
    """``cal1``, ``meas1``... the next unused name of ``kind`` in the visit."""
    if kind not in ("cal", "meas"):
        raise PrepError("kind is cal or meas")
    used = [int(m.group(2)) for p in Path(folder).iterdir()
            if (m := RECORDING.fullmatch(p.name)) and m.group(1) == kind]
    return f"{kind}{(max(used) + 1) if used else 1}"


def session1_lock(raw_root, subject):
    """(lock, metadata path, SHA-256) of the first measurement recording of
    session 1 that carries a lock; the subject's lock for every later session."""
    folder = visit_dir(raw_root, subject, "S001")
    found = []
    for path in sorted(folder.glob("meas*/session_metadata.json")):
        m = RECORDING.fullmatch(path.parent.name)
        if m:
            found.append((int(m.group(2)), path))
    for _, path in sorted(found):
        lock = load_json(path).get("ppg_led_lock")
        if lock is not None:
            return lock, path, sha256_file(path)
    raise PrepError(f"{subject} S001 không có bản ghi đo nào mang mã LED khóa")


# -- metadata --------------------------------------------------------------------------
def build_metadata(template, subject, session, lock, build, board):
    """Session metadata of one recording: the template with the visit's study
    fields, the board code and the research build; ``lock`` None for a
    calibration recording. Checked with ``validate_metadata``."""
    meta = json.loads(json.dumps(template))
    meta["subject_id"], meta["session_id"] = subject, session
    meta["ppg_led_lock"] = lock
    meta["device_id"] = board
    meta["firmware_version"] = build["app_version"]
    meta["firmware_commit"] = build["commit"]
    reasons = meta["null_reasons"]
    for name in ("subject_id", "session_id", "device_id", "firmware_version",
                 "firmware_commit", "ppg_led_lock"):
        if meta[name] is not None:
            reasons.pop(name, None)
    if lock is None:
        reasons["ppg_led_lock"] = ("bản ghi chỉnh LED (protocol 6.1): mã chưa khóa, không "
                                   "dùng cho phân tích")
    validate_metadata(meta)
    return meta


# -- device check ---------------------------------------------------------------------
def adc_range(registers):
    """SPO2_ADC_RGE (SPO2_CONFIG 0x0A bits 6:5) of a MAX30101 register image."""
    return int(registers["0x0A"], 16) >> 5 & 3


def check_device(identity, max30101_registers, builds, adc_rge, ping_ok):
    """Problems that keep measurement closed (operator wording); empty when the
    current MCU runs a research build, the chip the study ADC range, and the
    device answered a ping."""
    out = []
    if identity is None:
        out.append("chưa thấy 0xD1 (phiên bản firmware) của lần khởi động này")
    else:
        match = [b for b in builds if (b.get("elf_sha256"), b.get("app_version"),
                                       b.get("idf_version")) == (
            identity.get("elf_sha256"), identity.get("app_version"),
            identity.get("idf_version"))]
        if not match:
            out.append(f"firmware {identity.get('app_version')} "
                       f"({str(identity.get('elf_sha256'))[:12]}…) không có trong danh sách "
                       "firmware nghiên cứu")
    if max30101_registers is None:
        out.append("chưa thấy cấu hình MAX30101 đang chạy (0xD2)")
    elif adc_range(max30101_registers) != adc_rge:
        out.append(f"dải ADC {adc_range(max30101_registers)} khác dải nghiên cứu {adc_rge}")
    if not ping_ok:
        out.append("thiết bị chưa trả lời lệnh ping")
    return out


def checklist(config):
    """Items of the pre-session checklist in order (safety doc section 2 copy,
    then the protocol items)."""
    part = config["checklist"]
    return list(part["items"]) + list(part["extra"])


def approval_problem(config, today=None):
    """Why the ethics approval of the config cannot be ticked as met, or None: its
    number and its ISO date, not in the future, must be filled (2026-12-23)."""
    approval = config["participant"].get("ethics_approval") or {}
    number, text = (str(approval.get(name) or "").strip() for name in ("number", "date"))
    if not number or not text:
        return "config chưa có số và ngày của văn bản chấp thuận đạo đức (ethics_approval)"
    try:
        day = date.fromisoformat(text)
    except ValueError:
        return f"ngày chấp thuận đạo đức phải có dạng YYYY-MM-DD, đang ghi {text!r}"
    if day > (today or datetime.now(SITE).date()):
        return f"ngày chấp thuận đạo đức {text} nằm trong tương lai"
    return None


def checklist_record(config, config_sha256, answers, today=None):
    """Journal entry of the ticked checklist. ``answers``: one per item, either
    ``"met"`` or ``("not_applicable", reason)``; every item must be answered. The
    item on the ethics approval is met only with its number and date."""
    items = checklist(config)
    if len(answers) != len(items):
        raise PrepError("mọi mục của danh sách kiểm tra phải được trả lời")
    approval = config["checklist"]["approval_item"]
    if answers[approval] == "met" and approval_problem(config, today):
        raise PrepError(f"chưa đánh Đạt được mục {approval + 1}: "
                        f"{approval_problem(config, today)}")
    rows = []
    for text, answer in zip(items, answers):
        if answer == "met":
            rows.append({"item": text, "answer": "met"})
        elif isinstance(answer, tuple) and answer[0] == "not_applicable" and answer[1].strip():
            rows.append({"item": text, "answer": "not_applicable", "reason": answer[1].strip()})
        else:
            raise PrepError(f"mục chưa trả lời hoặc thiếu lý do: {text[:60]}…")
    return {"config_version": config["version"], "config_sha256": config_sha256,
            "ethics_approval": config["participant"].get("ethics_approval"),
            "items": rows}
