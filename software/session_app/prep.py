"""Preparation of a study session in the session app (spec section 5, decided
2026-11-27; participant gate and device check decided 2026-11-29).

Pure code apart from small reads and exclusive creates of files under the raw
root, which the functions name. Nothing here writes a recording.

- Participant mode opens only when the versioned app config holds every value
  of ``participant`` and the research firmware list has at least one build.
- A visit folder ``<raw>/SUB###/S00n/`` is created exclusively; an existing one
  opens only in recovery (spec 6.6, decided 2026-11-29: no new acquisition).
- The measurement metadata of session 1 holds the subject's LED lock; session 2
  takes it from there with that file's SHA-256 (protocol 6.1).
- Before measuring, the current MCU's 0xD1 must match a research build and the
  running MAX30101 0xD2 the study ADC range.
"""

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from software.data_io.packet_receiver import validate_metadata

SUBJECT = re.compile(r"SUB[0-9]{3}")
SESSIONS = ("S001", "S002")
VISIT_FILE = "visit.json"
VISIT_VERSION = "session-app-visit-v1"
GAP_DAYS = (7, 28)
RECORDING = re.compile(r"(cal|meas)([0-9]+)")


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


def participant_missing(config, repo):
    """What still keeps participant mode closed (operator wording); empty when it
    may open."""
    if config.get("version") != "session-app-v1":
        return ["config ứng dụng bản session-app-v1"]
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
    return out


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


def gap_days(raw_root, subject, now=None):
    """Days since the start of session 1, or None when there is none."""
    first = visit_info(raw_root, subject, "S001")
    if not first:
        return None
    start = datetime.fromisoformat(first["created_utc"])
    now = now or datetime.now(timezone.utc)
    return (now - start).total_seconds() / 86400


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


def checklist_record(config, config_sha256, answers):
    """Journal entry of the ticked checklist. ``answers``: one per item, either
    ``"met"`` or ``("not_applicable", reason)``; every item must be answered."""
    items = checklist(config)
    if len(answers) != len(items):
        raise PrepError("mọi mục của danh sách kiểm tra phải được trả lời")
    rows = []
    for text, answer in zip(items, answers):
        if answer == "met":
            rows.append({"item": text, "answer": "met"})
        elif isinstance(answer, tuple) and answer[0] == "not_applicable" and answer[1].strip():
            rows.append({"item": text, "answer": "not_applicable", "reason": answer[1].strip()})
        else:
            raise PrepError(f"mục chưa trả lời hoặc thiếu lý do: {text[:60]}…")
    return {"config_version": config["version"], "config_sha256": config_sha256,
            "items": rows}
