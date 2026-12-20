import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");

export default function globalSetup(): void {
  const python = process.env.SEISCANVAS_E2E_PYTHON ?? path.join(repoRoot, ".venv", "bin", "python");
  execFileSync(
    python,
    [path.join(repoRoot, "scripts", "generate_synthetic_fixtures.py"), "--if-missing"],
    { cwd: repoRoot, stdio: "inherit" },
  );
}
