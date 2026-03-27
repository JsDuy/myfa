# app/services/health_pipeline.py
import math
from threading import Lock
from app.core.data_cleaning.missing import fill_missing
from app.core.data_cleaning.outlier import remove_outlier
from app.core.data_cleaning.noise_filter import MovingAverageFilter
import time

DEVICE_STATE = {}
LAST_USED = {}
TTL = 3600  
STATE_LOCK = Lock()

def get_device_state(device_id: int):
    with STATE_LOCK: 
        now = time.time()

    # cleanup
        if len(LAST_USED) > 1000:  # tránh loop nhiều
            for k in list(LAST_USED.keys()):
                if now - LAST_USED[k] > TTL:
                    DEVICE_STATE.pop(k, None)
                    LAST_USED.pop(k, None)

        if device_id not in DEVICE_STATE:
            DEVICE_STATE[device_id] = {
                "last_hr": 80, "last_spo2": 98, "last_temp": 36.8,
                "hr_filter": MovingAverageFilter(5),
                "spo2_filter": MovingAverageFilter(5),
                "temp_filter": MovingAverageFilter(5),
            }

        LAST_USED[device_id] = now
        return DEVICE_STATE[device_id]


def clean_health_data(device_id: int, payload: dict):
    state = get_device_state(device_id)

    raw_hr = payload.get("heart_rate")
    raw_spo2 = payload.get("spo2")

    # MAX30102 hay gửi 0 khi chưa detect
    if raw_hr == 0:
        raw_hr = None

    if raw_spo2 == 0:
        raw_spo2 = None

    hr = fill_missing(raw_hr, state["last_hr"])
    hr = state["hr_filter"].filter(hr)

    spo2 = fill_missing(raw_spo2, state["last_spo2"])
    spo2 = state["spo2_filter"].filter(spo2)

    # 🌡️ TEMP: KHÔNG ĐƯỢC BỊA
    raw_temp = payload.get("temperature")

    if raw_temp is None:
        raw_temp = payload.get("temp")

    if raw_temp is None:
        raw_temp = payload.get("Temp")

    if raw_temp is not None:
        raw_temp = float(raw_temp)

    if raw_temp is None or raw_temp <= 0:
        temp = None
    else:
        temp = raw_temp
        temp = state["temp_filter"].filter(temp)
        temp = remove_outlier(temp, 34, 40, state["last_temp"])
        if temp is not None:
            state["last_temp"] = temp

    # Update state
    state["last_hr"] = hr
    state["last_spo2"] = spo2

    return {
        "heart_rate": int(round(hr)) if hr is not None else None,
        "spo2": int(round(spo2)) if spo2 is not None else None,
        "temperature": round(temp, 1) if temp is not None else None   # đổi thành 1 chữ số
    }