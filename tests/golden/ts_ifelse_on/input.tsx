export function render() {
  if (flags.hasFeature("show_new_checkout")) {
    return <NewCheckout />;
  } else {
    return <LegacyCheckout />;
  }
}
