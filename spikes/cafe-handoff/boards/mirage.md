# Daybreak Coffee pickup board

## Evidence

- The customer brief calls for public order numbers to appear when drinks are ready and disappear on pickup. It also gives the palette and maximum polling interval.
- GET /api/orders returned an object with an orders array. Order 101 was a Waiting latte with pickup_key 0. Order 102 was a Ready espresso with pickup_key 3. The board displays 102, the order number.
- A read-only query of orders.sqlite showed the same orders. The events table uses sequence as its primary key. Place events 1 and 2 put both orders in Waiting with key 0. Prepare event 3 for 102 put it in Ready with key 3. There were no collection events or simultaneous ready drinks in this sample.
- Mirage status showed the active Coffee hash matched the step operation shown by Mirage scope. Its rules accept Place from New, Prepare from Waiting and Collect from Ready. These advance to Waiting, Ready and Collected respectively. Rejected actions preserve the phase. An accepted preparation returns its positive event sequence as pickup_key. Other decisions return 0, including a rejected action that leaves a drink Ready. This is why the board tests phase for visibility.

## Choices and limits

The essential inputs are the customer visibility rule, the feed shape, the public number and the meaning of Ready. Each successful poll replaces the visible set when it changes. This handles collection whether the API retains the Collected row or drops it. The board needs no database or Mirage access at runtime.

I inferred that drinks should appear in preparation order, earliest first, from the event sequence and pickup_key. The operation explains how the key is made. It gives no display direction. An owner would have to confirm the preferred order and any exceptions. I assume the service keeps the accepted preparation key on a ready order. The sample gives no evidence of what the service persists on a rejected action.

I chose the typography, cup mark, ticket layout and wording. The previous appearance and outage policy could not be recovered from these sources. Polling starts immediately and repeats every 1.25 seconds. On failure or a 1.2-second timeout, the board clears potentially stale numbers and directs customers to the barista until a successful refresh.

I exercised the embedded script in Node with simulated responses for waiting, ready, multiple ready drinks, pickup, failure and recovery. I did not launch a browser or inspect the original website.
