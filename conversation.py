"""Bounded conversation context and conservative offline timetable routing."""
import re

DAY = r"(MON(?:DAY)?|TUE(?:SDAY)?|WED(?:NESDAY)?|THU(?:RSDAY)?|FRI(?:DAY)?|SAT(?:URDAY)?|SUN(?:DAY)?)"
PERIOD = r"(?:DURING |IN |AT )?P(?:ERIODS?)? *(\d{1,2})(?: *(?:TO|-) *P?(\d{1,2}))?"
DIV = r"((?:FY|SY|TY|BE) [A-Z])"


def recent(history):
    if not isinstance(history, list):
        return []
    return [{"question": h["question"][:300], "answer": h["answer"][:500]}
            for h in history[-4:] if isinstance(h, dict)
            and all(isinstance(h.get(k), str) for k in ("question", "answer"))]


def route(question, previous=None):
    q = " ".join(question.upper().split()).rstrip("?.!")
    if previous:
        name, args = previous
        match = re.fullmatch(r"(?:AND |WHAT ABOUT |HOW ABOUT |ON )?" + DAY, q)
        if match:
            return name, dict(args, day=match[1][:3])
        match = re.fullmatch(r"(?:AND |WHAT ABOUT |HOW ABOUT )?" + PERIOD, q)
        if match and "start_period" in args:
            return name, dict(args, start_period=int(match[1]), end_period=int(match[2] or match[1]))
    match = re.fullmatch(
        r"(?:SHOW (?:ME )?(?:THE )?)?(?:(?:TIMETABLE|SCHEDULE) FOR )?" + DIV +
        r"(?: TIMETABLE| SCHEDULE)? (?:ON |FOR )?" + DAY, q)
    if match:
        return "get_division_schedule", dict(division=match[1], day=match[2][:3])
    match = re.fullmatch(
        r"(?:IS (?:ROOM )?([A-Z]+\d+[A-Z]?) (?:FREE|AVAILABLE)|"
        r"(?:WHICH |FIND AVAILABLE )(LABS|ROOMS|CLASSROOMS)(?: ARE (?:FREE|AVAILABLE))?) (?:ON )?" + DAY + " " + PERIOD, q)
    if match:
        room, kind, day, start, end = match.groups()
        args = dict(day=day[:3], start_period=int(start), end_period=int(end or start))
        if room:
            return "check_room_availability", dict(args, room_query=room)
        if kind != "ROOMS":
            args["room_kind"] = kind[:-1]
        return "find_available_rooms", args


def local_answer(question, history, execute):
    request = None
    for turn in history:
        request = route(turn["question"], request)
    request = route(question, request)
    if not request:
        return None
    name, args = request
    result = execute(name, args)
    if result.get("status") in {"error", "ambiguous", "not_found"}:
        return result["message"]
    title = args["day"]
    if "start_period" in args:
        a, b = args["start_period"], args["end_period"]
        title += f" P{a}" + (f"-P{b}" if a != b else "")
    if "rooms" in result:
        rooms = ", ".join(r["code"] for r in result["rooms"]) or "None"
        return f"{title} | Free in the imported timetable: {rooms}"
    target = args.get("division") or args["room_query"]
    return "\n".join([f"{target} | {title}", result["message"], *result.get("summary", [])])
