import json
import sys


def choose(stock, event):
    if event != "Order":
        return "Refill"
    if stock["west"]:
        return "ShipWest"
    return "ShipEast" if stock["east"] else "Decline"


json.dump([choose(*row) for row in json.load(sys.stdin)], sys.stdout)
