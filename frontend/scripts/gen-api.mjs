// Contract-first côté front : les types TypeScript sont générés depuis contracts/openapi.
// Un changement de contrat casse la compilation du front si le code ne suit pas.
import { execSync } from "node:child_process";
const services = ["orders", "inventory", "payments", "auth", "dashboard", "logs"];
for (const s of services) {
  execSync(`npx openapi-typescript ../contracts/openapi/${s}.v1.yaml -o src/api/generated/${s}.ts`, { stdio: "inherit" });
}
