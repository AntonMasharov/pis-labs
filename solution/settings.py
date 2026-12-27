"""Shared service parameters, loaded once at startup."""

import json
from pathlib import Path

_config = json.loads(
    Path(__file__).with_name("service.json").read_text(encoding="utf-8")
)
COUNTRIES = _config["countries"]
PROCESSING_DAYS = _config["processingDays"]
if (
    not isinstance(COUNTRIES, list)
    or not COUNTRIES
    or not all(isinstance(item, str) and item.strip() for item in COUNTRIES)
):
    raise ValueError("service.json: укажите список стран.")
if type(PROCESSING_DAYS) is not int or PROCESSING_DAYS < 1:
    raise ValueError("service.json: срок должен быть положительным целым числом.")
