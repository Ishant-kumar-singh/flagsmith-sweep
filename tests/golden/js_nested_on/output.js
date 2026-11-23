function f() {
  {
    if (flagsmith.hasFeature("y")) {
      return "both";
    }
    return "x-only";
  }
  return "none";
}
