import { readFileSync } from "node:fs";

function choose([stock, event]) {
  if (event !== "Order") return "Refill";
  if (stock.east > 0) return "ShipEast";
  return stock.west > 0 ? "ShipWest" : "Decline";
}

const rows = JSON.parse(readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(rows.map(choose)));
