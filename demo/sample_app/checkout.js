import flagsmith from "flagsmith";

export function checkout(user) {
  const experience = flagsmith.hasFeature("show_new_checkout")
    ? "new-checkout"
    : "classic-checkout";

  if (flagsmith.hasFeature("new_onboarding")) {
    showOnboardingChecklist();
  } else {
    showGettingStartedLink();
  }

  if (flagsmith.hasFeature("legacy_banner")) {
    showLegacyBanner();
  } else {
    showCurrentPromotion();
  }

  // Sweep leaves compound conditions for a person to inspect.
  if (flagsmith.hasFeature("show_new_checkout") && user.isStaff) {
    recordStaffCheckoutPreview();
  }

  if (flagsmith.hasFeature("beta_feature") && user.isInBetaGroup) {
    showBetaDeliveryEstimate();
  }

  return renderCheckout(experience);
}
