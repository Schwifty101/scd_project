def needs_approval(spent: float, next_cost: float, cap: float) -> bool:
    """True when running the next step would push spend over the cap (human approval required)."""
    return spent + next_cost > cap
