"""Timestamps are stored in UTC, but a "day" in a filter or a report is a day in India (A29)."""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone


def business_zone() -> ZoneInfo:
    return ZoneInfo(settings.BUSINESS_TIME_ZONE)


def business_today() -> date:
    return timezone.localdate(timezone=business_zone())


def business_time(day: date, at: time) -> datetime:
    """business_time(day, time.min) is the first moment of that day in India, time.max the last."""
    return datetime.combine(day, at, tzinfo=business_zone())
