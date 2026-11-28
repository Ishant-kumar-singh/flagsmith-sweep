def catalog_for(flags, user):
    # Value variants and rollout-specific flags are reported, not rewritten.
    theme = flags.get_feature_value("dark_mode") or "light"
    checkout_variant = flags.get_feature_value("checkout_redesign") or "classic"
    header_variant = flags.get_feature_value("header_b_variant") or "variant_a"

    if flags.is_feature_enabled("employee_discount") and user.is_employee:
        apply_employee_pricing()

    if flags.is_feature_enabled("free_tier_limit"):
        enforce_free_tier_limit()

    if flags.is_feature_enabled("search_algo"):
        return search_with_current_index(theme, checkout_variant, header_variant)
    return search_with_legacy_index(theme, checkout_variant, header_variant)
