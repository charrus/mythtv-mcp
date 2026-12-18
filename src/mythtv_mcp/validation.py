"""Strict validation of the small, explicitly retained response surface."""

import re
from datetime import UTC, datetime


class BackendError(Exception):
    """Safe public error; never includes response contents or URLs."""


def invalid():
    raise BackendError("Invalid backend response")


def obj(value):
    if not isinstance(value, dict):
        invalid()
    return value


def integer(value):
    if type(value) is str and re.fullmatch(r"[0-9]{1,10}", value):
        value = int(value)
    if type(value) is not int or not 0 <= value <= 2**31 - 1:
        invalid()
    return value


def text(value):
    if not isinstance(value, str) or len(value) > 4096:
        invalid()
    return value


def boolean(value):
    if type(value) is bool:
        return value
    if type(value) is str and value in ("true", "false"):
        return value == "true"
    invalid()


def raw_status(value):
    if value is not None and type(value) not in (str, int):
        invalid()
    if isinstance(value, str):
        text(value)
    return value


def utc(value):
    if value in (None, ""):
        return None
    text(value)
    try:
        if "T" not in value:
            invalid()
        parsed = datetime.fromisoformat(value)
        # MythTV Services API specifies UTC, including older zone-less values.
        return (
            parsed.replace(tzinfo=parsed.tzinfo or UTC)
            .astimezone(UTC)
            .isoformat()
            .replace("+00:00", "Z")
        )
    except ValueError:
        invalid()


def program(item):
    item = obj(item)
    recording = obj(item.get("Recording", {}))
    channel = obj(item.get("Channel", {}))
    return {
        "channel_id": integer(channel.get("ChanId", 0)),
        "channel_name": text(channel.get("ChannelName", "")),
        "recording_start_time": utc(recording.get("StartTs")),
        "recording_end_time": utc(recording.get("EndTs")),
        "title": text(item.get("Title")),
        "subtitle": text(item.get("SubTitle", "")),
        "recorded_id": integer(recording.get("RecordedId", 0)),
        "record_rule_id": integer(recording.get("RecordId", 0)),
        "status": raw_status(recording.get("Status")),
        "start_time": utc(item.get("StartTime")),
        "end_time": utc(item.get("EndTime")),
    }


def guide_candidate(item):
    """Guide flags describe metadata, not measured broadcast resolution."""
    result = program(item)
    props = integer(item["VideoProps"]) if item.get("VideoProps") is not None else None
    if props is not None and props > 65535:
        invalid()
    result.update(
        {
            "program_id": text(item.get("ProgramId", "")),
            "series_id": text(item.get("SeriesId", "")),
            "category": text(item.get("Category", "")),
            "category_type": text(item.get("CatType", "")),
            "season": integer(item.get("Season", 0)),
            "episode": integer(item.get("Episode", 0)),
            "callsign": text(obj(item.get("Channel", {})).get("CallSign", "")),
            "video_props": props,
            "hd": bool(props & 2) if props else None,
        }
    )
    if not result["channel_id"] or not result["start_time"] or not result["end_time"]:
        invalid()
    if datetime.fromisoformat(result["end_time"]) <= datetime.fromisoformat(
        result["start_time"]
    ):
        invalid()
    return result


def rule(item):
    item = obj(item)
    return {
        "record_rule_id": integer(item.get("Id")),
        "title": text(item.get("Title")),
        "type": text(item.get("Type")),
        "inactive": boolean(item.get("Inactive")),
    }


def array(value, maximum):
    if not isinstance(value, list) or len(value) > maximum:
        invalid()
    return value


def page(payload, wrapper, key, normalize, start, count):
    data = obj(obj(payload).get(wrapper))
    values = array(data.get(key), count)
    total = integer(data.get("TotalAvailable"))
    if (
        integer(data.get("StartIndex", start)) != start
        or integer(data.get("Count", len(values))) != len(values)
        or (values and start + len(values) > total)
    ):
        invalid()
    items = [normalize(value) for value in values]
    next_index = start + len(items)
    return {
        "items": items,
        "start_index": start,
        "count": len(items),
        "total_available": total,
        "next_start_index": next_index
        if items and next_index < total and next_index <= 1_000_000
        else None,
    }
