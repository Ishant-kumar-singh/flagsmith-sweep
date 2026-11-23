if flags.is_feature_enabled("show_new_checkout"):
    render_new()
else:
    render_old()
