"""
Time Tools — current time and date utilities.
"""

from datetime import datetime, timezone, timedelta

from langchain_core.tools import tool


# West Africa Time (UTC+1)
WAT = timezone(timedelta(hours=1))


@tool
def get_current_time() -> str:
    """Get the current date and time. Use this whenever you need to know what time it is.

    Returns the current time in both WAT (West Africa Time) and UTC,
    plus the current day of the week.
    """
    now_utc = datetime.now(timezone.utc)
    now_wat = now_utc.astimezone(WAT)

    return (
        f"Current time (WAT): {now_wat.strftime('%A, %B %d, %Y at %I:%M %p')} WAT\n"
        f"Current time (UTC): {now_utc.strftime('%Y-%m-%dT%H:%M:%S')} UTC\n"
        f"ISO format for scheduling (UTC): {now_utc.strftime('%Y-%m-%dT%H:%M:%S')}"
    )
