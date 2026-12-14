### Fixed
- agentic-delivery: the `merge_train.py verify` budget warning skips NaN, infinite and negative recorded wall times instead of dropping the warning, and policy `train_scope_budgets` rejects an empty scope key and duplicate stage names within a scope. Follow-up to #2714.
