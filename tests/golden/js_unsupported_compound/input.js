function f() {
  if (!flagsmith.hasFeature("x") && user.isAdmin) {
    return "a";
  } else {
    return "b";
  }
}
