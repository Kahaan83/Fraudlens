import type { Me, Role } from "../lib/api";

export function me(role: Role): Me {
  return { id: "00000000-0000-4000-8000-000000000001", email: `${role}@example.test`, role, display_name: null };
}
