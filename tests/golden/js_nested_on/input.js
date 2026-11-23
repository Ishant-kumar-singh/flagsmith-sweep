function f() {
  if (flagsmith.hasFeature("x")) {
    if (flagsmith.hasFeature("y")) {
      return "both";
    }
    return "x-only";
  }
  return "none";
}
