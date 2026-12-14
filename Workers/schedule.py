"""Optional local scheduler. No tasks are scheduled on installation."""

from datetime import timedelta
from zoneinfo import ZoneInfo
from Backend.store import check, settings, tx, audit
from StudyMCP.jobs import enqueue_request


def schedule(now, zone="Asia/Taipei"):
    check(zone in ("Asia/Taipei", "Asia/Shanghai"), "不支持的时区")
    local = now.astimezone(ZoneInfo(zone))
    if local.weekday() != 5 or local.hour < 22:
        return []
    day = local.date() + timedelta(days=1)
    kind = "月测" if day.month != (day + timedelta(days=7)).month else "周测"
    if day.isoformat() > "2027-12-31":
        return []
    result = []
    for subject in ("数学", "SS"):
        with tx() as c:
            if day.isoformat() < settings(c)["start"]:
                continue
            try:
                jid = enqueue_request(
                    c,
                    "generate_exam",
                    dict(
                        subject=subject,
                        exam_date=day.isoformat(),
                        exam_type=kind,
                        question_count=5,
                        total_score=100,
                    ),
                    origin="schedule",
                )
                result.append(jid)
            except ValueError:
                audit(c, "定时命题跳过", [day.isoformat(), subject, "未满足命题条件"])
    return result
