"""Evidence-based readiness diagnosis and the operator disposition chain.

The diagnostic is deliberately separate from the historical dashboard:

* ``ready`` is a confirmed success that can enter the ready pool;
* ``revoked`` is a definitive end of the attempt (the device was taken back)
  and it can never become a ready attempt;
* ``watch-stop`` only means the pre-allocated observation budget ran out, so
  the attempt's later readiness is unknown (right-censored evidence).

The verdict is anchored at the window's checkpoint age (``horizon``).  It is
pure over the normalized attempt records, so clock-origin shifts, delivery
splits, reordering and identical re-delivery cannot move the conclusion.
"""
