# Decision memo: where late deliveries come from, and what to fix first

Data: Olist public e-commerce dataset, orders up to Aug 2018

## Problem

I started this project assuming late deliveries were the reason Olist customers don't come back. That turned out to be mostly wrong. Almost nobody comes back, late or not.

What late deliveries do hurt is reviews, and by a lot. On a marketplace, reviews are what a new buyer looks at before trusting a seller they've never heard of, so this is still worth fixing. This memo is about where the late orders come from and what I'd do first.

## Evidence

- Only 6.8% of orders arrive late, but those orders average 2.27 stars compared with 4.29 for on-time ones. The gap is 2.0 stars (95% CI 1.98 to 2.06), and it shows up in all 21 states with enough reviews, so it isn't a regional thing.
- 62.4% of late orders get a 1 or 2 star review. For on-time orders it's 9.3%.
- Lateness comes in bursts. In a typical month about 4.5% of orders are late. In Nov 2017 (Black Friday) it was 12.4%, in Feb 2018 14.1%, and in Mar 2018 19.0%.
- 20 sellers are late significantly more often than average. They handle 8.6% of deliveries but cause 15.2% of the late ones.
- Repeat purchase is around 2% no matter what (2.0% after an on-time first order vs 1.6% after a late one). That difference is borderline. The one clear case is orders 15+ days late, where repeat buying drops to about 1%, though that's based on only 10 repeat customers.

## Recommendation

Two things, in this order.

**1. Plan for the peaks.** Most of the damage happens in a few months of the year. Before the next Black Friday and the Feb–Mar period, I'd book extra carrier capacity ahead of time and add a few days to the estimated delivery date for those weeks. A slightly later date that we actually hit is better than an optimistic one we miss.

**2. Talk to the 20 flagged sellers.** Show them their late rate, work out whether the delay happens before handover to the carrier or in transit, and agree on a target. If nothing improves after a quarter, rank them lower in search or limit how far they can ship.

What I wouldn't do: launch a retention campaign built around faster delivery. The data doesn't back delivery as the main reason people don't return.

## Expected impact

This is a rough estimate, not a forecast. If peak months ran at the normal ~4.5% late rate instead of 12–19%, a big share of the year's late orders would go away, and most of the 1–2 star reviews with them. The README has my estimate of what poor reviews cost and the assumptions behind it. Estimate: lateness added about 3,392 extra 1–2 star reviews. I'd use that number to judge whether this is worth doing, not as a promise.

## Risks and what the data can't tell us

- The data stops in Aug 2018. Olist's operations today could look very different.
- I can show that late orders get worse reviews. I can't measure how many sales a bad review costs, because the dataset has no traffic or conversion data.
- I don't know what caused the Feb–Mar 2018 spike. If it was a one-off event, planning capacity around it would be wasted money.
- Pushing delivery dates later could put some buyers off at checkout.
- Some flagged sellers might be late because of where they ship to, not how they work. That needs checking before anyone gets penalised.

## How we'd measure success

- Late rate during peak weeks, aiming for something close to the normal ~4.5%
- Share of 1–2 star reviews
- Late rate of the 20 flagged sellers, quarter over quarter
- Guardrail: checkout conversion, in case later delivery dates scare people off

I'd test the later delivery dates in one region first as an A/B test before rolling them out everywhere.
