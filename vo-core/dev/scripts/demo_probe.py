env = env  # noqa: F821
for m in ("account.account", "account.journal", "account.tax", "account.move", "res.partner", "account.tax.group", "account.tax.repartition.line", "account.partial.reconcile", "account.move.line"):
    print("PROBE", m, env[m].with_context(active_test=False).search_count([]))
