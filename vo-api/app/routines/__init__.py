"""Routines (plans/routines-design.md, demo item 3, 2026-12-18; plans/close-owner-gap-plan.md S4): office work that runs by itself at a set local
time, for example the morning briefing at 07:30, delivered in the app (Reports > Delivered) and nowhere else.

"It must not just run on its own" (SOW R03 / P1): a person sets a routine up as a draft (manage_routines), a manager approves it
(approve_routines), and the approval is checked again at every run. The control tower's pause stops every run. No model is called, nothing is
sent outside the app and nothing is written to Odoo.

  clock.py     when a slot is due: a pure function, tested without waiting
  registry.py  the kinds of routine (today: the briefing) and what each one does in a run
  runner.py    the loop in the api process (main.py lifespan, only with VO_ROUTINES_ENABLED and the mirror): claim a slot, run it, deliver
  service.py   what the /schedules routes check and change

Kept here, with no imports, so the control tower and the activity screen can read the heartbeat without loading the runner (and RunSkipped,
so collections.py can raise it without importing the runner).
"""

import datetime as dt

HEARTBEAT_KEY = "routines_heartbeat"  # app_settings: {"at": iso}, written by the runner at every tick
ALIVE_WITHIN = dt.timedelta(minutes=2)  # the runner ticks every 30 s: a beat older than this means it is not running


class RunSkipped(Exception):
    """Raised inside a run to end it as skipped with `reason` (a code the screens translate): nothing the run made is kept and nothing is
    delivered. `to_draft`: the routine's approval no longer holds, so it goes back to draft, as when the same check fails before the run."""

    def __init__(self, reason: str, *, to_draft: bool = False):
        super().__init__(reason)
        self.reason, self.to_draft = reason, to_draft
