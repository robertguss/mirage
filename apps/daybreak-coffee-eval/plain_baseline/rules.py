def step_order(order_state, action, sequence):
    if sequence <= 0 or order_state["pickup_key"] < 0:
        raise ValueError("Invalid sequence or pickup_key")
    phase = order_state["phase"]
    if phase == "New" and action == "Place":
        return {"accepted": True, "state": {"phase": "Waiting", "pickup_key": 0}}
    if phase == "Waiting" and action == "Prepare":
        return {"accepted": True, "state": {"phase": "Ready", "pickup_key": sequence}}
    if phase == "Ready" and action == "Collect":
        return {"accepted": True, "state": {"phase": "Collected", "pickup_key": 0}}
    return {"accepted": False, "state": dict(order_state)}
