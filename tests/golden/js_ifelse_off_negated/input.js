function boot() {
  if (!flagsmith.hasFeature("legacy_banner")) {
    showLegacyBanner();
  } else {
    hide();
  }
}
