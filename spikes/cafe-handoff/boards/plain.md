# Daybreak Coffee pickup board

## Evidence

- The brief requires customer-facing numbers for ready drinks, removal on pickup, and updates within 1.5 seconds. It specifies the service route, page format, palette and ticket markup.
- A GET of `/api/orders` returned an object with an `orders` array. Each row had a numeric `number`, a drink name, a `phase` and a numeric `pickup_key`. The response listed 101 (Ready, 5), 102 (Ready, 3) and 103 (Waiting, 0), in that order.
- The read-only SQLite database agreed with that snapshot. The orders table uses `number` as its primary key. In the events table, all three Place events had phase Waiting and key 0. Prepare put 102 into Ready at sequence 3 and 101 into Ready at sequence 5. Each resulting key matched the event sequence.

## Implementation and assumptions

The board fetches the same-origin endpoint every second and displays only numbers with phase Ready. Each response replaces the previous set, so a ticket disappears when its row vanishes or leaves Ready. The endpoint, array shape, number, and phase were essential. The database informed the sort order and is unnecessary at runtime.

I inferred that the longest-ready drink should appear first. Sorting by ascending pickup_key puts 102 before 101 even though the API lists 101 first. I chose ascending number for ties. The sample shows no ties and cannot establish the intended display order or whether the key has other meanings.

There were no pickup events. I assumed pickup removes the row or changes its phase. I could not establish how pickup, cancellation, or repeat preparation affects the fields, or whether other phases should appear. The owner would need to confirm these rules and the preferred ordering. If pickup leaves a Ready row in place and changes only its key, this board would keep showing that number.

I chose a separate empty message and clear the numbers on a failed refresh to avoid directing a customer to a stale order. The board retries automatically. The brief did not specify outage behavior, the original layout or branding beyond the name and palette.
