# V2 routing proposal (for professor approval — NOT implemented)

## Motivation

Phases C and D found little state-level headroom for the four-action initial routing decision. Visible
AI failures escalate to the human queue automatically, so a single initial choice rarely changes the
outcome. V2 would give the agent control over the moments where V1 / V1.1 hard-codes the consequence.

## Proposed decision points

1. **Initial routing:** `AI`, `HUMAN_NORMAL`, `HUMAN_HIGH`, `WAIT`, `CALLBACK`.
2. **After a visible AI failure** (new decision point; AI masked for this contact):
   `HUMAN_NORMAL`, `HUMAN_HIGH`, `WAIT`, `CALLBACK`.

## Design constraints

- A single homogeneous human pool, as in V1. Priority changes **queue order only** (`HUMAN_HIGH` is
  served before `HUMAN_NORMAL`; callbacks keep the lowest priority). It never changes service time or
  quality.
- Minimal masks are kept and extended only by the "AI masked after its own failure" rule.
- No new hidden observation: the post-failure state uses the same observable features, plus
  `routing_attempt_count` / `waiting_time_so_far`, which already exist.
- The reward coefficients are unchanged, and new mechanisms would follow the Phase D pre-registration
  discipline.
- Before any PPO training, a V2 headroom analysis (the Phase C protocol) is required.

## Open questions for approval

- Should `HUMAN_HIGH` be capacity-limited, for example a maximum share of the queue, to avoid trivial
  "everything high" policies?
- Should the post-failure decision also be offered after a *discovered* false AI resolution, at the recontact?
