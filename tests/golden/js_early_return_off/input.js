export async function loadUser(id) {
  if (!flagsmith.hasFeature("beta_feature")) return null;
  return db.users.get(id);
}
