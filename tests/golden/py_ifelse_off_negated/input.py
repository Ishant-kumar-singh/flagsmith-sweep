def handler():
    if not flags.is_feature_enabled("legacy_banner"):
        clear_banner()
    else:
        show_banner()
